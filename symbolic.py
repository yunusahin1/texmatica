"""Exact, bounded polynomial checks. Never evaluate model-generated code."""
import re
import ast
import copy
from fractions import Fraction
from symbolic_engine import CHECK_OPERATIONS, SymbolicError, available as engine_available, run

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
    if not isinstance(claim, dict):
        raise CheckError("Unsupported calculation.")
    op = claim.get("operation")
    if op in CHECK_OPERATIONS:
        try:
            result = run(op, claim.get("left"), claim.get("right"))
        except SymbolicError as exc:
            raise CheckError(str(exc)) from exc
        if result["status"]=="inconclusive":
            raise CheckError("Symbolic equivalence could not be decided.")
        return result["status"]=="verified"
    if op not in OPERATIONS:
        raise CheckError("Unsupported calculation.")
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

def grounded_excerpt(body, evidence):
    if not isinstance(evidence,str) or not evidence.strip() or len(evidence)>2000:
        return None
    if evidence in body:
        return evidence
    # Allow formatting-only whitespace differences. Do not strip TeX commands,
    # normalize signs, rewrite coefficients or accept fuzzy semantic matches.
    chunks = re.split(r"\s+", evidence.strip())
    if len(chunks)<2:
        return None
    pattern = r"\s+".join(re.escape(chunk) for chunk in chunks)
    match = re.search(pattern, body)
    return match.group() if match else None

def exact_number(expression):
    """Parse a tiny bounded arithmetic grammar; no eval or executable code."""
    value = expression.strip()
    value = value.replace(r"\cdot","*").replace(r"\times","*")
    value = value.replace(r"\left","").replace(r"\right","")
    value = re.sub(r"\^\s*\{([0-9]{1,2})\}",r"^\1",value)
    if len(value)>160 or not re.fullmatch(r"[0-9+\-*/^()\s]+",value):
        raise CheckError("Unsupported numerical expression.")
    if "**" in value or "//" in value:
        raise CheckError("Unsupported arithmetic operator.")
    value = value.replace("^","**")
    try:
        node = ast.parse(value.strip(),mode="eval")
    except (SyntaxError,ValueError,RecursionError) as exc:
        raise CheckError("Invalid numerical expression.") from exc
    if sum(1 for _ in ast.walk(node))>64:
        raise CheckError("Numerical expression too complex.")
    def visit(n):
        if isinstance(n,ast.Constant) and type(n.value) is int and abs(n.value)<10**32:
            return Fraction(n.value)
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.UAdd,ast.USub)):
            v=visit(n.operand)
            return -v if isinstance(n.op,ast.USub) else v
        if isinstance(n,ast.BinOp):
            a,b=visit(n.left),visit(n.right)
            if isinstance(n.op,ast.Add): v=a+b
            elif isinstance(n.op,ast.Sub): v=a-b
            elif isinstance(n.op,ast.Mult): v=a*b
            elif isinstance(n.op,ast.Div):
                if not b: raise CheckError("Division by zero.")
                v=a/b
            elif isinstance(n.op,ast.Pow):
                if b.denominator!=1 or not 0<=b<=24 or abs(a)>10**32:
                    raise CheckError("Exponent outside supported range.")
                v=a**int(b)
            else: raise CheckError("Unsupported arithmetic operation.")
            if v.numerator.bit_length()>512 or v.denominator.bit_length()>512:
                raise CheckError("Arithmetic size limit exceeded.")
            return v
        raise CheckError("Unsupported arithmetic expression.")
    return visit(node.body)

MATH_SPANS = re.compile(r"(?<!\\)\$\$([^$]+)\$\$|(?<!\\)\$([^$\n]+)\$|\\\((.*?)\\\)|\\\[(.*?)\\\]",re.S)
LITERAL_DERIVATIVE = re.compile(r"\bthe derivative of \$([^$\n]+)\$ is \$([^$\n]+)\$",re.I)
LITERAL_IDENTITY = re.compile(r"\bfor all (?:real )?\$x\$[, ]+\$([^$\n=]+)=([^$\n=]+)\$",re.I)

def elementary_tex(text):
    text=re.sub(r"\\(sin|cos|exp)\s*\^\s*(?:\{([0-8])\}|([0-8]))\s*\(([xyz])\)",
                lambda m:f"{m[1]}({m[4]})^{m[2] or m[3]}",text)
    text=re.sub(r"\\(sin|cos|exp)\s*(?=\()",r"\1",text)
    text=re.sub(r"\^\{(-?[0-8])\}",r"^\1",text)
    text=text.replace(r"\cdot","*").replace(r"\times","*")
    return re.sub(r"(?<=\d)\s*(?=[xyz])","*",text).strip()

def literal_symbolic_claims(body):
    """Check narrowly recognized, complete TeX claims without model extraction."""
    if not engine_available():
        return [],[]
    failures,checked=[],[]
    source=re.sub(r"(?<!\\)%[^\n]*","",body)
    for pattern,kind in ((LITERAL_DERIVATIVE,"derivative"),(LITERAL_IDENTITY,"identity")):
        for match in pattern.finditer(source):
            if len(checked)>=4:
                return failures,checked
            preceding=source[max(0,match.start()-80):match.start()].rsplit(".",1)[-1]
            if re.search(r"\b(?:not|false|mistake|incorrect|wrong)\b",preceding,re.I):
                continue
            left,right=map(elementary_tex,match.groups())
            if re.search(r"(?<![A-Za-z])[yz](?![A-Za-z])",left+" "+right):
                continue
            try:
                status=run("symbolic_"+kind,left,right)["status"]
            except SymbolicError:
                continue
            if status=="inconclusive":
                continue
            evidence=match.group()
            checked.append((kind,evidence))
            if status=="refuted":
                failures.append("literal symbolic "+kind+" failed for "+evidence)
    return failures,checked

def literal_equalities(body):
    """Independently check fully numeric displayed/inline equalities.

    Unsupported expressions and symbolic equations are not evaluated. These
    are potential issues, not proof checking or evidence of author intent.
    """
    failures, checked = [], 0
    source = re.sub(r"(?<!\\)%[^\n]*","",body)
    for match in MATH_SPANS.finditer(source):
        expr=next(group for group in match.groups() if group is not None).strip()
        if "=" not in expr or len(expr)>400 or checked>=MAX_CLAIMS:
            continue
        try:
            pieces=expr.split("=")
            if not 2<=len(pieces)<=8: continue
            values=[exact_number(piece) for piece in pieces]
        except (CheckError,ArithmeticError,ValueError):
            continue
        checked+=1
        if any(value!=values[0] for value in values[1:]):
            failures.append("numerical equality failed for "+expr)
    return failures, checked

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
        grounded = grounded_excerpt(body, evidence)
        if grounded is None:
            raise CheckError("Claim evidence must be an exact excerpt of the reviewed body.")
        if re.match(r"^[\s&]*=",grounded):
            raise CheckError("A continuation row alone does not establish both sides of an equality.")
        if not verify_claim(claim):
            failures.append(f"{claim['operation']} failed for {evidence}")
    return failures

def inspect_claims(body, extracted, *, checked_literals=()):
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
        if isinstance(claim,dict):
            evidence=grounded_excerpt(body,claim.get("evidence"))
            if evidence and any(claim.get("operation") in (kind,"rational_"+kind,"symbolic_"+kind)
                                and (evidence in literal or literal in evidence)
                                for kind,literal in checked_literals):
                continue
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
an empty claims array. Include up to 16 claims, prioritizing final answers. Avoid pure numerical equalities (checked separately),
Diophantine definitions with symbolic parameters, tuple existence claims, or
proof statements. Do not force an extraction when no supported calculation exists.
For aligned calculations, copy the complete equality. A continuation row starting with &= is
not sufficient evidence by itself.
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

SYMBOLIC_SCHEMA = copy.deepcopy(CHECK_SCHEMA)
_symbolic_properties = SYMBOLIC_SCHEMA["properties"]["claims"]["items"]["properties"]
_symbolic_properties["operation"]["enum"].extend(CHECK_OPERATIONS)
_symbolic_properties.update(left={"type": "string"}, right={"type": "string"})


def extraction_spec(body):
    if not engine_available() or not re.search(r"\\(?:sin|cos|exp)\b|\b[yz]\b", body):
        return EXTRACTION_PROMPT, CHECK_SCHEMA
    extension = """
The preceding expression restrictions apply to the earlier operations.
For explicit symbolic claims also use symbolic_identity, symbolic_derivative or
symbolic_antiderivative. Set left to the original function or first side, and
right to the proposed derivative, primitive (ignore +C), or second side.
Use only x, y, z, pi, integers, sin(...), cos(...), exp(...), and arithmetic
with explicit multiplication and literal powers from -8 to 8. Differentiate
with respect to x only. Give the same exact evidence as for other claims.
Do not change variables or silently simplify the claimed result.
"""
    return EXTRACTION_PROMPT.replace("LATEX BODY:", extension+"\nLATEX BODY:"), SYMBOLIC_SCHEMA
