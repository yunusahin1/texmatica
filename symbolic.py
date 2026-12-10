"""Exact, bounded polynomial checks. Never evaluate model-generated code."""
import re
from fractions import Fraction

MAX_DEGREE = 24
MAX_CLAIMS = 16
OPERATIONS = ["identity", "derivative", "antiderivative", "definite_integral", "value", "root"]
COEFFICIENTS = {"type": "array", "minItems": 1, "maxItems": MAX_DEGREE + 1,
                "items": {"type": "string"}}
CHECK_SCHEMA = {
    "type": "object", "required": ["claims"],
    "properties": {"claims": {"type": "array", "maxItems": MAX_CLAIMS,
        "items": {"type": "object",
            "required": ["operation", "evidence", "p", "q", "a", "b", "result"],
            "properties": {
                "operation": {"type": "string", "enum": OPERATIONS},
                "evidence": {"type": "string"}, "p": COEFFICIENTS,
                "q": COEFFICIENTS, "a": {"type": "string"},
                "b": {"type": "string"}, "result": {"type": "string"},
            }}}}
}

class CheckError(ValueError):
    pass

def rational(value):
    # Deliberately reject expressions, floats, exponent notation and enormous integers.
    if not isinstance(value, str) or not re.fullmatch(r"-?\d{1,32}(?:/[1-9]\d{0,31})?", value):
        raise CheckError("Expected a bounded integer or rational coefficient.")
    return Fraction(value)

def polynomial(values):
    if not isinstance(values, list) or not 1 <= len(values) <= MAX_DEGREE + 1:
        raise CheckError("Invalid polynomial coefficient count.")
    return trim(tuple(map(rational, values)))

def trim(p):
    while len(p) > 1 and p[-1] == 0:
        p = p[:-1]
    return p or (Fraction(0),)

def derivative(p):
    return trim(tuple(i * c for i, c in enumerate(p) if i))

def antiderivative(p):
    return (Fraction(0),) + tuple(c / (i + 1) for i, c in enumerate(p))

def evaluate(p, x):
    result = Fraction(0)
    for coefficient in reversed(p):
        result = result * x + coefficient
    return result

def verify_claim(claim):
    """Return True only if the supplied mathematical representation checks out."""
    if not isinstance(claim, dict) or claim.get("operation") not in OPERATIONS:
        raise CheckError("Unsupported calculation.")
    op = claim["operation"]
    p = polynomial(claim.get("p"))
    if op in ("identity", "derivative", "antiderivative"):
        q = polynomial(claim.get("q"))
        if op == "identity":
            return p == q
        if op == "derivative":
            return derivative(p) == q
        return derivative(q) == p
    a = rational(claim.get("a"))
    if op == "root":
        return evaluate(p, a) == 0
    expected = rational(claim.get("result"))
    if op == "value":
        return evaluate(p, a) == expected
    b = rational(claim.get("b"))
    primitive = antiderivative(p)
    return evaluate(primitive, b) - evaluate(primitive, a) == expected

def check_claims(body, extracted):
    """Check exact supplied representations; extraction coverage is not guaranteed."""
    if not isinstance(extracted, dict):
        raise CheckError("Expected a claim object.")
    claims = extracted.get("claims")
    if not isinstance(claims, list) or len(claims) > MAX_CLAIMS:
        raise CheckError("Invalid extracted claim count.")
    failures = []
    for claim in claims:
        if not isinstance(claim, dict):
            raise CheckError("Malformed claim.")
        evidence = claim.get("evidence")
        if not isinstance(evidence, str) or not evidence.strip() or len(evidence) > 2000 or evidence not in body:
            raise CheckError("Claim evidence must be an exact excerpt of the reviewed body.")
        if not verify_claim(claim):
            failures.append(f"{claim['operation']} failed for {evidence}")
    return failures

EXTRACTION_PROMPT = """
Extract explicit, checkable univariate polynomial calculations from the LaTeX
below. Do NOT solve, correct or invent claims. Copy an exact substring of the
body as evidence for each claim. If there are no supported calculations, return
an empty claims array. Include up to 16 claims, prioritizing final answers.
Use coefficients in ascending powers: [\"2\", \"3\", \"1\"] means 2+3x+x^2.
Coefficients and scalar values must be integer or rational strings like \"-3/2\".
Only extract calculations that can be faithfully expressed this way:
- identity: p and q are the two polynomial sides.
- derivative: p is the original and q the claimed derivative.
- antiderivative: p is the integrand and q the claimed primitive (ignore +C).
- definite_integral: p integrand, a lower bound, b upper bound, result claimed value.
- value: p polynomial, a argument, result claimed value.
- root: p is equation moved to zero, a is one claimed root (not completeness).
For unused fields use q=[\"0\"] and scalar fields \"0\". Do not extract symbolic
parameters, transcendental functions, approximate numbers, multivariate
expressions or general theorem claims. Do not silently correct wrong answers.
LA TEX BODY:
"""
