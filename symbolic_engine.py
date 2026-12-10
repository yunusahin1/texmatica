"""Optional exact symbolic computation from a closed grammar, in a bounded worker."""
import ast
import importlib.util
import json
import os
import operator
import re
import subprocess
import sys

CHECK_OPERATIONS = ("symbolic_identity", "symbolic_derivative", "symbolic_antiderivative")
COMPUTE_OPERATIONS = ("simplify", "differentiate")
MAX_EXPRESSION = 180


class SymbolicError(ValueError):
    pass


def available():
    return importlib.util.find_spec("sympy") is not None


def calculation_request(request):
    match = re.fullmatch(r"(?:please\s+)?(simplify|differentiate)\s+(.+?)\s*[.?]?",
                         request.strip(), re.I)
    if not match:
        return None
    operation, expression = match.groups()
    if set(re.findall(r"[A-Za-z]+", expression)) - {"x", "y", "z", "pi", "sin", "cos", "exp"}:
        return None
    try:
        syntax(expression)
    except SymbolicError:
        return None
    return operation.lower(), expression


def calculation_text(plan):
    operation, expression = plan
    result = run(operation, expression)
    text = "Exact symbolic result: " + result["value"]
    if result["restricted_domain"]:
        text += "\nThe original expression's domain restrictions still apply."
    return text


def syntax(expression):
    if (not isinstance(expression, str) or len(expression) > MAX_EXPRESSION
            or not re.fullmatch(r"[A-Za-z0-9+*/^() \t-]+", expression)):
        raise SymbolicError("Expected a short symbolic expression.")
    if "//" in expression:
        raise SymbolicError("Floor division is unsupported.")
    try:
        node = ast.parse(expression.strip().replace("^", "**"), mode="eval")
    except (SyntaxError, ValueError) as exc:
        raise SymbolicError("Invalid symbolic expression.") from exc
    if sum(1 for _ in ast.walk(node)) > 55:
        raise SymbolicError("Expression is too complex.")
    return node.body


def run(operation, left, right=None):
    if operation not in CHECK_OPERATIONS + COMPUTE_OPERATIONS:
        raise SymbolicError("Unknown symbolic operation.")
    syntax(left)
    if operation in CHECK_OPERATIONS:
        syntax(right)
    if not available():
        raise SymbolicError("Install the optional symbolic engine with python -m pip install 'texmatica[symbolic]'.")
    request = {"operation": operation, "left": left, "right": right}
    try:
        result = subprocess.run(
            [sys.executable, "-m", "symbolic_engine"], input=json.dumps(request),
            text=True, capture_output=True, timeout=8, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SymbolicError("Symbolic computation exceeded its execution budget.") from exc
    if result.returncode:
        raise SymbolicError(result.stdout.strip()[:240] or "Symbolic computation did not complete.")
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise SymbolicError("Invalid response from symbolic computation.") from exc


def calculate(request):
    import sympy as sp

    x, y, z = sp.symbols("x y z", real=True)
    names = {"x": x, "y": y, "z": z, "pi": sp.pi}
    funcs = {"sin": sp.sin, "cos": sp.cos, "exp": sp.exp}
    arithmetic = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}
    denominators = []

    def convert(node):
        if isinstance(node, ast.Constant) and type(node.value) is int and abs(node.value) < 10**9:
            return sp.Integer(node.value)
        if isinstance(node, ast.Name) and node.id in names:
            return names[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = convert(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in funcs and len(node.args) == 1 and not node.keywords):
            return funcs[node.func.id](convert(node.args[0]))
        if isinstance(node, ast.BinOp):
            a = convert(node.left)
            op = type(node.op)
            if op is ast.Pow:
                exponent = node.right
                sign = 1
                if isinstance(exponent, ast.UnaryOp) and isinstance(exponent.op, ast.USub):
                    sign, exponent = -1, exponent.operand
                if not isinstance(exponent, ast.Constant) or type(exponent.value) is not int or not 0 <= exponent.value <= 8:
                    raise SymbolicError("Powers must have literal integer exponents between -8 and 8.")
                if sign < 0:
                    denominators.append(a)
                return a**(sign*exponent.value)
            b = convert(node.right)
            if op is ast.Div:
                denominators.append(b)
                return a/b
            if op in arithmetic:
                return arithmetic[op](a, b)
        raise SymbolicError("Use integers, x/y/z, pi, arithmetic, and sin, cos or exp.")

    def reduce(expression):
        return sp.trigsimp(sp.cancel(expression))

    operation = request["operation"]
    left = convert(syntax(request["left"]))
    right = convert(syntax(request["right"])) if operation in CHECK_OPERATIONS else None
    expressions = [left] + ([] if right is None else [right])
    if any(expr.has(sp.zoo, sp.nan, sp.oo, -sp.oo) for expr in expressions):
        raise SymbolicError("Non-finite expression.")
    if any(d.is_zero is True for d in denominators):
        raise SymbolicError("Division by zero.")
    if operation=="differentiate":
        variables=left.free_symbols
        if len(variables)>1 and x not in variables:
            raise SymbolicError("The differentiation variable is ambiguous. Use x as the variable.")
        left=sp.diff(left,next(iter(variables)) if len(variables)==1 else x)
    elif operation=="symbolic_derivative":
        left = sp.diff(left, x)
    elif operation == "symbolic_antiderivative":
        right = sp.diff(right, x)
    if operation in COMPUTE_OPERATIONS:
        value = str(reduce(left))
        if len(value) > 600:
            raise SymbolicError("Symbolic result is too large.")
        return {"value": value, "restricted_domain": bool(denominators)}
    if operation not in CHECK_OPERATIONS:
        raise SymbolicError("Unknown symbolic operation.")
    if reduce(left - right) == 0:
        return {"status": "verified"}
    for sample in ((0, 0, 0), (1, 1, 1), (-1, 2, 3), (sp.pi/2, 2, -1), (2, -1, 1)):
        substitution = dict(zip((x, y, z), sample))
        if any(d.subs(substitution).is_zero is not False for d in denominators):
            continue
        difference = (left - right).subs(substitution)
        if difference.is_finite is True and difference.is_zero is False:
            return {"status": "refuted"}
    return {"status": "inconclusive"}


if __name__ == "__main__":
    try:
        if os.name == "posix":
            import resource
            resource.setrlimit(resource.RLIMIT_CPU, (6, 6))
            if sys.platform.startswith("linux"):
                resource.setrlimit(resource.RLIMIT_AS, (768 * 1024**2,) * 2)
        print(json.dumps(calculate(json.loads(sys.stdin.read(4096)))))
    except Exception as exc:
        print(str(exc)[:240])
        sys.exit(1)
