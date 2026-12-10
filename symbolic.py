"""Exact, bounded polynomial checks. Never evaluate model-generated code."""
import re
from fractions import Fraction

MAX_DEGREE = 24
MAX_CLAIMS = 16
OPERATIONS = ["identity", "derivative", "antiderivative", "definite_integral", "value", "root",
              "rational_identity", "rational_derivative", "matrix_product",
              "determinant", "linear_solution", "matrix_inverse"]
MATRIX = {"type": "array", "minItems": 1, "maxItems": 8,
          "items": {"type": "array", "minItems": 1, "maxItems": 8,
                    "items": {"type": "string"}}}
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
                "den_p": COEFFICIENTS, "den_q": COEFFICIENTS,
                "matrix_a": MATRIX, "matrix_b": MATRIX, "matrix_c": MATRIX,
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

def multiply(p, q):
    result = [Fraction(0)] * (len(p) + len(q) - 1)
    for i, a in enumerate(p):
        for j, b in enumerate(q):
            result[i+j] += a*b
    return trim(tuple(result))

def subtract(p, q):
    result = [Fraction(0)] * max(len(p), len(q))
    for i, a in enumerate(p):
        result[i] += a
    for i, b in enumerate(q):
        result[i] -= b
    return trim(tuple(result))

def matrix(raw):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 8:
        raise CheckError("Expected a matrix with 1 to 8 rows.")
    if not all(isinstance(row, list) and 1 <= len(row) <= 8 for row in raw):
        raise CheckError("Invalid matrix row.")
    if any(len(row) != len(raw[0]) for row in raw):
        raise CheckError("Ragged matrix.")
    return tuple(tuple(map(rational, row)) for row in raw)

def matmul(a, b):
    if len(a[0]) != len(b):
        raise CheckError("Incompatible matrix shapes.")
    return tuple(tuple(sum(x*y for x,y in zip(row, column))
                       for column in zip(*b)) for row in a)

def determinant(a):
    n = len(a)
    if len(a[0]) != n:
        raise CheckError("Determinant requires a square matrix.")
    rows = [list(row) for row in a]
    det = Fraction(1)
    for k in range(n):
        pivot = next((i for i in range(k,n) if rows[i][k]), None)
        if pivot is None:
            return Fraction(0)
        if pivot != k:
            rows[k], rows[pivot] = rows[pivot], rows[k]
            det = -det
        value = rows[k][k]
        det *= value
        for i in range(k+1,n):
            factor = rows[i][k] / value
            for j in range(k+1,n):
                rows[i][j] -= factor * rows[k][j]
            rows[i][k] = Fraction(0)
    return det

def verify_extended(claim, op):
    if op.startswith("rational_"):
        p,q = polynomial(claim.get("p")), polynomial(claim.get("q"))
        d,e = polynomial(claim.get("den_p")), polynomial(claim.get("den_q"))
        if not any(d) or not any(e):
            raise CheckError("Zero rational denominator.")
        if op == "rational_identity":
            return multiply(p,e) == multiply(q,d)
        numerator = subtract(multiply(derivative(p),d), multiply(p,derivative(d)))
        return multiply(numerator,e) == multiply(q,multiply(d,d))
    a = matrix(claim.get("matrix_a"))
    if op == "determinant":
        return determinant(a) == rational(claim.get("result"))
    b = matrix(claim.get("matrix_b"))
    if op == "matrix_inverse":
        if len(a) != len(a[0]) or len(b) != len(a) or len(b[0]) != len(a):
            return False
        identity = tuple(tuple(Fraction(i==j) for j in range(len(a))) for i in range(len(a)))
        return matmul(a,b) == identity
    c = matrix(claim.get("matrix_c"))
    if op == "linear_solution" and (len(b[0]) != 1 or len(c[0]) != 1):
        raise CheckError("A candidate solution and right-hand side must be column vectors.")
    return matmul(a,b) == c

def verify_claim(claim):
    """Return True only if the supplied mathematical representation checks out."""
    if not isinstance(claim, dict) or claim.get("operation") not in OPERATIONS:
        raise CheckError("Unsupported calculation.")
    op = claim["operation"]
    if op in OPERATIONS[6:]:
        return verify_extended(claim, op)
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

def inspect_claims(body, extracted):
    """Keep valid, grounded claims even if another extraction is malformed.

    Invalid extraction is not a mathematical counterexample. Never verify a
    claim whose evidence is absent; never silently mark a skipped claim passed.
    """
    if not isinstance(extracted, dict):
        raise CheckError("Expected a claim object.")
    claims = extracted.get("claims")
    if not isinstance(claims, list) or len(claims) > MAX_CLAIMS:
        raise CheckError("Invalid extracted claim count.")
    failures, skipped, checked = [], 0, 0
    for claim in claims:
        try:
            failures.extend(check_claims(body, {"claims": [claim]}))
            checked += 1
        except (CheckError, ValueError, TypeError, ZeroDivisionError):
            skipped += 1
    return failures, skipped, checked

EXTRACTION_PROMPT = """
Extract explicit, checkable polynomial, rational-function and matrix calculations from the LaTeX
below. Do NOT solve, correct or invent claims. Copy an exact substring of the
body as evidence for each claim. Copy exactly, including LaTeX commands, whitespace
and punctuation. Omit uncertain, unsupported or ungrounded claims; never paraphrase
evidence or convert it into different notation. If there are no supported calculations, return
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
- rational_identity: p/den_p equals q/den_q on the common domain; include both denominators.
- rational_derivative: p/den_p is the function, q/den_q the claimed derivative.
- matrix_product: matrix_a times matrix_b equals matrix_c.
- determinant: matrix_a is square; result is the claimed determinant.
- linear_solution: matrix_a is A, matrix_b is candidate column x, matrix_c is column b in Ax=b (not uniqueness).
- matrix_inverse: matrix_b is claimed inverse of square matrix_a.
Use rectangular arrays of rational strings, at most 8 by 8. For unused fields use p=q=[\"0\"] and scalar fields \"0\". Omit unused optional matrix/denominator fields. Do not extract symbolic
parameters, transcendental functions, approximate numbers, multivariate
expressions or general theorem claims. Do not silently correct wrong answers.
LATEX BODY:
"""
