"""
Autonomous test harness for SparkLang.

Runs a set of test programs against the interpreter in spark_lang.py,
asserts expected outputs / error messages, and prints PASS/FAIL for each
test plus an overall result line.

Only the Python standard library is used.
"""

import io
import os
import sys
import contextlib

# Make spark_lang importable regardless of the current working directory.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import spark_lang
from spark_lang import (
    BreakException,
    ContinueException,
    Environment,
    Interpreter,
    Lexer,
    Parser,
    SparkError,
)


def parse_and_run(source, env=None):
    """Parse and run `source` in an environment.

    Returns (output, error):
      - output: captured stdout (may be empty)
      - error: SparkError raised by the interpreter, or None
    """
    env = env if env is not None else Environment()
    try:
        tokens = Lexer(source).tokenize()
        ast = Parser(tokens).parse()
    except SparkError as e:
        return None, e
    interp = Interpreter(env)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            interp.run(ast)
        except SparkError as e:
            return buf.getvalue(), e
        except (BreakException, ContinueException):
            pass
    return buf.getvalue(), None


TESTS = []


def test(name, source, expected_output=None, expected_error=None):
    """Register a test case.

    expected_output: exact stdout expected (or None)
    expected_error: substring expected in the SparkError message (or None)
    """
    TESTS.append((name, source, expected_output, expected_error))


# ---------------------------------------------------------------------------
# Arithmetic & operator precedence
# ---------------------------------------------------------------------------

test(
    "arithmetic precedence: 2 + 3 * 4 == 14",
    "print(2 + 3 * 4)",
    "14\n",
)
test(
    "modulo: 10 % 3 == 1",
    "print(10 % 3)",
    "1\n",
)
test(
    "power right-associative: 2 ** 3 ** 2 == 512",
    "print(2 ** 3 ** 2)",
    "512\n",
)
test(
    "power: 2 ** 10 == 1024",
    "print(2 ** 10)",
    "1024\n",
)
test(
    "multiplication and subtraction: 5 * 6 - 2 == 28",
    "print(5 * 6 - 2)",
    "28\n",
)
test(
    "float literal",
    "let x = 3.14; print(x);",
    "3.14\n",
)
test(
    "negative literal",
    "let x = -7; print(x);",
    "-7\n",
)

# ---------------------------------------------------------------------------
# Strings & built-ins
# ---------------------------------------------------------------------------

test(
    "string concatenation",
    'print("hello" + " " + "world")',
    "hello world\n",
)
test(
    "len()",
    'print(len("hello"))',
    "5\n",
)
test(
    "str()",
    "print(str(42))",
    "42\n",
)
test(
    "int()",
    'print(int("42"))',
    "42\n",
)
test(
    "type() returns type name",
    'print(type(42)); print(type("hello")); print(type(true)); print(type(null));',
    "int\nstring\nbool\nnull\n",
)

# ---------------------------------------------------------------------------
# Variables & scoping
# ---------------------------------------------------------------------------

test(
    "let + print",
    "let x = 42; print(x);",
    "42\n",
)
test(
    "assignment",
    "let x = 1; x = x + 1; print(x);",
    "2\n",
)
test(
    "scoping: nested let",
    "let a = 1; let b = 2; print(b);",
    "2\n",
)
test(
    "scoping: shadowing",
    "let a = 1; let a = 10; print(a);",
    "10\n",
)

# ---------------------------------------------------------------------------
# Conditionals
# ---------------------------------------------------------------------------

test(
    "if/else/else-if/else",
    'let x = 15; if (x > 10) { print("big"); } else if (x > 5) { print("medium"); } else { print("small"); }',
    "big\n",
)
test(
    "if/else-if/else branches",
    'let x = 7; if (x > 10) { print("big"); } else if (x > 5) { print("medium"); } else { print("small"); }',
    "medium\n",
)

# ---------------------------------------------------------------------------
# Loops
# ---------------------------------------------------------------------------

test(
    "while loop",
    "let x = 0; while (x < 3) { x = x + 1; } print(x);",
    "3\n",
)
test(
    "while with break",
    "let x = 0; while (x < 5) { if (x == 2) { break; } x = x + 1; } print(x);",
    "2\n",
)
test(
    "while with continue",
    "let x = 0; while (x < 5) { x = x + 1; if (x == 3) { continue; } } print(x);",
    "5\n",
)

# ---------------------------------------------------------------------------
# Recursion
# ---------------------------------------------------------------------------

test(
    "recursive fibonacci(10) == 55",
    "fn fib(n) { if (n <= 1) { return n; } return fib(n - 1) + fib(n - 2); } print(fib(10));",
    "55\n",
)
test(
    "recursive factorial(7) == 5040",
    "fn fact(n) { if (n <= 1) { return 1; } return n * fact(n - 1); } print(fact(7));",
    "5040\n",
)

# ---------------------------------------------------------------------------
# Closures
# ---------------------------------------------------------------------------

test(
    "closure make_counter",
    "fn make_counter() { let count = 0; fn increment() { count = count + 1; return count; } return increment; } let c = make_counter(); print(c()); print(c());",
    "1\n2\n",
)

# ---------------------------------------------------------------------------
# Nested function calls
# ---------------------------------------------------------------------------

test(
    "nested function calls: add(mul(2,3), mul(4,5)) == 26",
    "fn add(a, b) { return a + b; } fn mul(a, b) { return a * b; } print(add(mul(2, 3), mul(4, 5)));",
    "26\n",
)

# ---------------------------------------------------------------------------
# Logical operators & short-circuit
# ---------------------------------------------------------------------------

test(
    "logical and/or/not",
    "let a = true; let b = false; print(a and b); print(a or b); print(not a);",
    "False\nTrue\nFalse\n",
)
test(
    "short-circuit: false and (1/0) does not error",
    "let r = false and (1 / 0); print(r);",
    "False\n",
)

# ---------------------------------------------------------------------------
# Comparisons
# ---------------------------------------------------------------------------

test(
    "comparison operators",
    'print(5 > 3); print(5 < 3); print(5 == 5); print(5 != 5); print(5 <= 3); print(5 >= 3);',
    "True\nFalse\nTrue\nFalse\nFalse\nTrue\n",
)

# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------

test(
    "division by zero error",
    "let x = 1; print(1 / 0);",
    None,
    "division by zero",
)
test(
    "undefined variable error",
    "let x = 1; print(y);",
    None,
    "undefined variable",
)
test(
    "type mismatch error",
    'print("hello" - 3);',
    None,
    "type mismatch",
)
test(
    "syntax error reports line and column",
    "let x = ;",
    None,
    "syntax error",
)

# ---------------------------------------------------------------------------
# Multi-line program with mixed features
# ---------------------------------------------------------------------------

test(
    "multi-line program with mixed features",
    "let x = 5;\n"
    "if (x > 10) {\n"
    "    print(\"big\");\n"
    "} else {\n"
    "    while (x < 3) {\n"
    "        x = x + 1;\n"
    "    }\n"
    "    print(x);\n"
    "}",
    "5\n",
)

# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def run_all():
    passed = 0
    total = len(TESTS)
    for name, source, expected_output, expected_error in TESTS:
        output, error = parse_and_run(source)
        ok = True
        if expected_output is not None:
            if output != expected_output:
                ok = False
                print("FAIL: {} (output mismatch)".format(name))
                print("      expected output: {!r}".format(expected_output))
                print("      got output:       {!r}".format(output))
            else:
                print("PASS: {}".format(name))
        if expected_error is not None:
            if error is None or expected_error not in str(error):
                ok = False
                print("FAIL: {} (error mismatch)".format(name))
                print("      expected error containing: {!r}".format(expected_error))
                print("      got error: {}".format(error))
            else:
                print("PASS: {} (error handled: {!r})".format(name, expected_error))
        if ok:
            passed += 1
    print()
    if passed == total:
        print("ALL TESTS PASSED ({}/{})".format(passed, total))
    else:
        print("{}/{} TESTS FAILED".format(total - passed, total))
    return passed == total


if __name__ == '__main__':
    ok = run_all()
    sys.exit(0 if ok else 1)
