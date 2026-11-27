"""
SparkLang -- a small, self-contained programming language interpreter.

Architecture
------------
  * Lexer      : tokenizes source text into Token objects (type, value, line, col)
  * Parser     : recursive-descent parser producing an AST
  * AST        : separate classes for each node type
  * Evaluator  : tree-walking expression evaluator
  * Interpreter: statement-level execution (loops, calls, scoping, closures)
  * REPL       : interactive Read-Eval-Print loop with a ">>> " prompt

Only the Python standard library is used. No external dependencies.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class SparkError(Exception):
    """Base error for SparkLang (syntax or runtime)."""

    def __init__(self, message, line=None, col=None):
        super().__init__(message)
        self.message = message
        self.line = line
        self.col = col

    def __str__(self):
        return self.message


class BreakException(Exception):
    """Raised when a ``break`` statement is encountered."""


class ContinueException(Exception):
    """Raised when a ``continue`` statement is encountered."""


class ReturnException(Exception):
    """Raised when a ``return`` statement is encountered."""

    def __init__(self, value):
        super().__init__(value)
        self.value = value


# ---------------------------------------------------------------------------
# Token types / keywords
# ---------------------------------------------------------------------------

KEYWORD_MAP = {
    'let': 'LET',
    'fn': 'FN',
    'if': 'IF',
    'else': 'ELSE',
    'while': 'WHILE',
    'return': 'RETURN',
    'print': 'PRINT',
    'true': 'TRUE',
    'false': 'FALSE',
    'null': 'NULL',
    'break': 'BREAK',
    'continue': 'CONTINUE',
}


class Token:
    """A lexed token with type, value and position information."""

    __slots__ = ('type', 'value', 'line', 'col')

    def __init__(self, type, value, line, col):
        self.type = type
        self.value = value
        self.line = line
        self.col = col

    def __repr__(self):
        return "Token(type={!r}, value={!r}, line={}, col={})".format(
            self.type, self.value, self.line, self.col)


# ---------------------------------------------------------------------------
# Lexer
# ---------------------------------------------------------------------------

class Lexer:
    """Tokenizes source text into a list of Token objects."""

    def __init__(self, source):
        self.source = source
        self.pos = 0
        self.line = 1
        self.col = 1
        self.tokens = []

    def _skip_whitespace(self):
        while self.pos < len(self.source):
            ch = self.source[self.pos]
            if ch.isspace():
                if ch == '\n':
                    self.line += 1
                    self.col = 1
                else:
                    self.col += 1
                self.pos += 1
            else:
                break

    def _advance(self):
        ch = self.source[self.pos]
        self.pos += 1
        self.col += 1
        return ch

    def _lex_number(self):
        start = self.pos
        if self.source[self.pos] == '-':
            self.pos += 1
        while self.pos < len(self.source) and (
                self.source[self.pos].isdigit() or self.source[self.pos] == '.'):
            self.pos += 1
        num_str = self.source[start:self.pos]
        if '.' in num_str:
            value = float(num_str)
            token_type = 'NUMBER'
        else:
            value = int(num_str)
            token_type = 'NUMBER'
        self.tokens.append(Token(token_type, value, self.line, self.col))

    def _lex_string(self):
        start = self.pos
        self.pos += 1  # skip opening quote
        buf = []
        closed = False
        while self.pos < len(self.source):
            ch = self.source[self.pos]
            if ch == '\\':
                if self.pos + 1 < len(self.source):
                    nxt = self.source[self.pos + 1]
                    escapes = {'n': '\n', 't': '\t', 'r': '\r', '\\': '\\',
                               '"': '"', '0': '\0'}
                    if nxt in escapes:
                        buf.append(escapes[nxt])
                        self.pos += 2
                        continue
                    buf.append('\\')
                    self.pos += 2
                    continue
                buf.append('\\')
                break
            if ch == '"':
                self.pos += 1
                closed = True
                break
            buf.append(ch)
            self.pos += 1
        if not closed:
            raise SparkError(
                "syntax error: unterminated string at line {}, column {}".format(
                    self.line, self.col))
        value = ''.join(buf)
        self.tokens.append(Token('STRING', value, self.line, self.col))

    def _lex_identifier(self):
        start = self.pos
        while self.pos < len(self.source) and (
                self.source[self.pos].isalnum() or self.source[self.pos] == '_'):
            self._advance()
        word = self.source[start:self.pos]
        if word in KEYWORD_MAP:
            token_type = KEYWORD_MAP[word]
        elif word in ('and', 'or', 'not'):
            token_type = 'OP'
        else:
            token_type = 'IDENT'
        self.tokens.append(Token(token_type, word, self.line, self.col))

    def _lex_operator(self):
        ch = self.source[self.pos]
        # multi-character operators
        if ch == '*' and self.source[self.pos + 1:self.pos + 2] == '*':
            self.pos += 2
            self.tokens.append(Token('OP', '**', self.line, self.col))
            return
        if ch == '=' and self.source[self.pos + 1:self.pos + 2] == '=':
            self.pos += 2
            self.tokens.append(Token('OP', '==', self.line, self.col))
            return
        if ch == '!' and self.source[self.pos + 1:self.pos + 2] == '=':
            self.pos += 2
            self.tokens.append(Token('OP', '!=', self.line, self.col))
            return
        if ch == '<' and self.source[self.pos + 1:self.pos + 2] == '=':
            self.pos += 2
            self.tokens.append(Token('OP', '<=', self.line, self.col))
            return
        if ch == '>' and self.source[self.pos + 1:self.pos + 2] == '=':
            self.pos += 2
            self.tokens.append(Token('OP', '>=', self.line, self.col))
            return
        # single-character operators
        self.tokens.append(Token('OP', ch, self.line, self.col))
        self._advance()

    def tokenize(self):
        while self.pos < len(self.source):
            ch = self.source[self.pos]
            if ch.isspace():
                self._skip_whitespace()
                continue
            if ch == '/':
                if self.source[self.pos + 1:self.pos + 2] == '//':
                    self.pos += 2
                    while self.pos < len(self.source) and self.source[self.pos] != '\n':
                        self._advance()
                    continue
                if self.source[self.pos + 1:self.pos + 2] == '/*':
                    self.pos += 2
                    while self.pos < len(self.source) and not (
                            self.source[self.pos] == '*' and
                            self.source[self.pos + 1:self.pos + 2] == '/'):
                        self._advance()
                    self.pos += 2
                    continue
                # division operator
                self._advance()
                self.tokens.append(Token('OP', '/', self.line, self.col))
                continue
            if ch.isdigit() or (ch == '-' and self.source[self.pos + 1:self.pos + 2].isdigit()):
                self._lex_number()
                continue
            if ch == '"':
                self._lex_string()
                continue
            if ch in '(){}[],;:.':
                self._advance()
                self.tokens.append(Token('PUNCT', ch, self.line, self.col))
                continue
            if ch.isalpha() or ch == '_':
                self._lex_identifier()
                continue
            if ch in '+-*/%=<>!':
                self._lex_operator()
                continue
            self._advance()
            raise SparkError(
                "syntax error: unexpected character {!r} at line {}, column {}".format(
                    ch, self.line, self.col))
        return self.tokens


# ---------------------------------------------------------------------------
# AST nodes
# ---------------------------------------------------------------------------

class Node:
    def __init__(self):
        self.line = None
        self.col = None


class Program(Node):
    def __init__(self, body):
        super().__init__()
        self.body = body


class LetStmt(Node):
    def __init__(self, name, expr):
        super().__init__()
        self.name = name
        self.expr = expr


class AssignStmt(Node):
    def __init__(self, name, expr):
        super().__init__()
        self.name = name
        self.expr = expr


class ExprStmt(Node):
    def __init__(self, expr):
        super().__init__()
        self.expr = expr


class PrintStmt(Node):
    def __init__(self, expr):
        super().__init__()
        self.expr = expr


class IfStmt(Node):
    def __init__(self, cond, body):
        super().__init__()
        self.cond = cond
        self.body = body
        self.else_cond = None
        self.else_body = None
        self.else_if = None


class WhileStmt(Node):
    def __init__(self, cond, body):
        super().__init__()
        self.cond = cond
        self.body = body


class FnDecl(Node):
    def __init__(self, name, params, body):
        super().__init__()
        self.name = name
        self.params = params
        self.body = body
        self.env = None


class FnCall(Node):
    def __init__(self, name, args):
        super().__init__()
        self.name = name
        self.args = args


class BinaryOpNode(Node):
    def __init__(self, op, left, right):
        super().__init__()
        self.op = op
        self.left = left
        self.right = right


class UnaryOpNode(Node):
    def __init__(self, op, operand):
        super().__init__()
        self.op = op
        self.operand = operand


class ReturnStmt(Node):
    def __init__(self, expr=None):
        super().__init__()
        self.expr = expr


class BreakStmt(Node):
    def __init__(self):
        super().__init__()


class ContinueStmt(Node):
    def __init__(self):
        super().__init__()


# ---------------------------------------------------------------------------
# Parser (recursive descent)
# ---------------------------------------------------------------------------

class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def peek(self):
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return Token('EOF', None, 0, 0)

    def peek_next(self):
        if self.pos + 1 < len(self.tokens):
            return self.tokens[self.pos + 1]
        return Token('EOF', None, 0, 0)

    def next(self):
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def match(self, ttype, value=None):
        tok = self.peek()
        if tok.type == ttype and (value is None or tok.value == value):
            return tok
        return None

    def expect(self, ttype, value=None):
        tok = self.match(ttype, value)
        if tok is None:
            cur = self.peek()
            expected = ttype if value is None else "{} {}".format(ttype, value)
            raise SparkError(
                "syntax error: expected {} but found {} {} at line {}, column {}".format(
                    expected, cur.type, cur.value, cur.line, cur.col),
                line=cur.line, col=cur.col)
        return self.next()

    def consume_semi(self):
        tok = self.match('PUNCT', ';')
        if tok is not None:
            self.next()

    def error(self, msg, line=None, col=None):
        if line is not None:
            raise SparkError(
                "syntax error: {} at line {}, column {}".format(msg, line, col),
                line=line, col=col)
        raise SparkError("syntax error: {}".format(msg))

    # ---- statement parsing ----

    def parse_statement(self, start_tok):
        if start_tok.type == 'LET':
            return self.parse_let(start_tok)
        if start_tok.type == 'IF':
            return self.parse_if(start_tok)
        if start_tok.type == 'WHILE':
            return self.parse_while(start_tok)
        if start_tok.type == 'FN':
            return self.parse_fn_decl(start_tok)
        if start_tok.type == 'RETURN':
            return self.parse_return(start_tok)
        if start_tok.type == 'PRINT':
            return self.parse_print(start_tok)
        if start_tok.type == 'BREAK':
            return self.parse_break(start_tok)
        if start_tok.type == 'CONTINUE':
            return self.parse_continue(start_tok)
        return self.parse_expression_statement(start_tok)

    def parse_let(self, start_tok):
        self.expect('LET')
        name_tok = self.expect('IDENT')
        name = name_tok.value
        self.expect('OP', '=')
        expr = self.parse_expr()
        self.consume_semi()
        node = LetStmt(name, expr)
        node.line = start_tok.line
        node.col = start_tok.col
        return node

    def parse_if(self, start_tok):
        self.expect('IF')
        self.expect('PUNCT', '(')
        cond = self.parse_expr()
        self.expect('PUNCT', ')')
        self.expect('PUNCT', '{')
        body = self.parse_stmt_list()
        self.expect('PUNCT', '}')
        node = IfStmt(cond, body)
        node.line = start_tok.line
        node.col = start_tok.col
        if self.peek().type == 'ELSE':
            self.next()  # consume ELSE
            if self.peek().type == 'IF':
                self.next()  # consume IF (else-if keyword)
                self.expect('PUNCT', '(')
                cond2 = self.parse_expr()
                self.expect('PUNCT', ')')
                self.expect('PUNCT', '{')
                body2 = self.parse_stmt_list()
                self.expect('PUNCT', '}')
                else_if = IfStmt(cond2, body2)
                else_if.line = start_tok.line
                else_if.col = start_tok.col
                if self.peek().type == 'ELSE':
                    self.next()  # consume ELSE
                    self.expect('PUNCT', '{')
                    body3 = self.parse_stmt_list()
                    self.expect('PUNCT', '}')
                    else_if.else_body = body3
                node.else_if = else_if
            else:
                self.expect('PUNCT', '{')
                body3 = self.parse_stmt_list()
                self.expect('PUNCT', '}')
                node.else_body = body3
        return node

    def parse_while(self, start_tok):
        self.expect('WHILE')
        self.expect('PUNCT', '(')
        cond = self.parse_expr()
        self.expect('PUNCT', ')')
        self.expect('PUNCT', '{')
        body = self.parse_stmt_list()
        self.expect('PUNCT', '}')
        node = WhileStmt(cond, body)
        node.line = start_tok.line
        node.col = start_tok.col
        return node

    def parse_fn_decl(self, start_tok):
        self.expect('FN')
        name_tok = self.expect('IDENT')
        name = name_tok.value
        self.expect('PUNCT', '(')
        params = self.parse_params()
        self.expect('PUNCT', ')')
        self.expect('PUNCT', '{')
        body = self.parse_stmt_list()
        self.expect('PUNCT', '}')
        node = FnDecl(name, params, body)
        node.line = start_tok.line
        node.col = start_tok.col
        return node

    def parse_params(self):
        params = []
        if self.match('IDENT'):
            params.append(self.next().value)
            while self.match('PUNCT', ','):
                self.next()
                if self.match('IDENT'):
                    params.append(self.next().value)
        return params

    def parse_print(self, start_tok):
        self.expect('PRINT')
        self.expect('PUNCT', '(')
        expr = self.parse_expr()
        self.expect('PUNCT', ')')
        self.consume_semi()
        node = PrintStmt(expr)
        node.line = start_tok.line
        node.col = start_tok.col
        return node

    def parse_return(self, start_tok):
        self.expect('RETURN')
        tok = self.peek()
        if tok.type == 'PUNCT' and tok.value == ';':
            expr = None
        elif tok.type == 'PUNCT' and tok.value == '(':
            self.next()
            expr = self.parse_expr()
            self.expect('PUNCT', ')')
        else:
            expr = self.parse_expr()
        self.consume_semi()
        node = ReturnStmt(expr)
        node.line = start_tok.line
        node.col = start_tok.col
        return node

    def parse_break(self, start_tok):
        self.expect('BREAK')
        self.consume_semi()
        node = BreakStmt()
        node.line = start_tok.line
        node.col = start_tok.col
        return node

    def parse_continue(self, start_tok):
        self.expect('CONTINUE')
        self.consume_semi()
        node = ContinueStmt()
        node.line = start_tok.line
        node.col = start_tok.col
        return node

    def parse_expression_statement(self, start_tok):
        if self.match('IDENT'):
            ident = self.next()
            if self.match('OP', '='):
                self.next()  # consume '='
                expr = self.parse_expr()
                node = AssignStmt(ident.value, expr)
                node.line = start_tok.line
                node.col = start_tok.col
                self.consume_semi()
                return node
        expr = self.parse_expr()
        node = ExprStmt(expr)
        node.line = start_tok.line
        node.col = start_tok.col
        self.consume_semi()
        return node

    def parse_stmt_list(self):
        stmts = []
        while True:
            tok = self.peek()
            if tok.type == 'PUNCT' and tok.value in (';', '}'):
                return stmts
            stmt = self.parse_statement(tok)
            stmts.append(stmt)
        return stmts

    def parse(self):
        stmts = []
        while True:
            tok = self.peek()
            if tok.type == 'EOF' or (tok.type == 'PUNCT' and tok.value in (';', '}')):
                break
            stmt = self.parse_statement(tok)
            stmts.append(stmt)
        return Program(stmts)

    # ---- expression parsing (precedence climbing via explicit levels) ----

    def parse_expr(self):
        return self.parse_or()

    def parse_or(self):
        left = self.parse_and()
        while self.match('OP', 'or'):
            op = self.next()
            right = self.parse_and()
            left = BinaryOpNode(op, left, right)
        return left

    def parse_and(self):
        left = self.parse_not()
        while self.match('OP', 'and'):
            op = self.next()
            right = self.parse_not()
            left = BinaryOpNode(op, left, right)
        return left

    def parse_not(self):
        if self.match('OP', 'not'):
            op = self.next()
            operand = self.parse_not()
            node = UnaryOpNode(op, operand)
            return node
        return self.parse_comparison()

    def parse_comparison(self):
        left = self.parse_additive()
        while (self.match('OP', '==') or self.match('OP', '!=') or
               self.match('OP', '<') or self.match('OP', '>') or
               self.match('OP', '<=') or self.match('OP', '>=')):
            op = self.next()
            right = self.parse_additive()
            left = BinaryOpNode(op, left, right)
        return left

    def parse_additive(self):
        left = self.parse_multiplicative()
        while (self.match('OP', '+') or self.match('OP', '-')):
            op = self.next()
            right = self.parse_multiplicative()
            left = BinaryOpNode(op, left, right)
        return left

    def parse_multiplicative(self):
        left = self.parse_power()
        while (self.match('OP', '*') or self.match('OP', '/') or self.match('OP', '%')):
            op = self.next()
            right = self.parse_power()
            left = BinaryOpNode(op, left, right)
        return left

    def parse_power(self):
        left = self.parse_unary()
        if self.match('OP', '**'):
            op = self.next()
            right = self.parse_power()  # right-associative
            left = BinaryOpNode(op, left, right)
        return left

    def parse_unary(self):
        if self.match('OP', '-'):
            op = self.next()
            operand = self.parse_unary()
            node = UnaryOpNode(op, operand)
            return node
        if self.match('OP', '+'):
            op = self.next()
            operand = self.parse_unary()
            node = UnaryOpNode(op, operand)
            return node
        return self.parse_primary()

    def parse_primary(self):
        tok = self.peek()
        if tok.type == 'NUMBER':
            self.next()
            return NumberNode(tok.value)
        if tok.type == 'STRING':
            self.next()
            return StringNode(tok.value)
        if tok.type == 'IDENT':
            nxt = self.peek_next()
            if nxt.type == 'PUNCT' and nxt.value == '(':
                return self.parse_call()
            self.next()
            return IdentifierNode(tok.value)
        if tok.type == 'TRUE':
            self.next()
            return BoolNode(True)
        if tok.type == 'FALSE':
            self.next()
            return BoolNode(False)
        if tok.type == 'NULL':
            self.next()
            return NullNode()
        if tok.type == 'PUNCT' and tok.value == '(':
            self.next()
            expr = self.parse_expr()
            if self.peek().type != 'PUNCT' or self.peek().value != ')':
                self.error("expected ')' at line {}, column {}".format(
                    self.peek().line, self.peek().col))
            self.next()
            return expr
        self.error("unexpected token {} {} at line {}, column {}".format(
            tok.type, tok.value, tok.line, tok.col))

    def parse_call(self):
        name_tok = self.expect('IDENT')
        name = name_tok.value
        self.expect('PUNCT', '(')
        args = []
        if self.match('PUNCT', ')'):
            pass
        else:
            args.append(self.parse_expr())
            while self.match('PUNCT', ','):
                self.next()
                args.append(self.parse_expr())
        self.expect('PUNCT', ')')
        return FnCall(name, args)


# ---------------------------------------------------------------------------
# Built-in functions
# ---------------------------------------------------------------------------

def _builtin_print(args, current_line):
    if len(args) != 1:
        raise SparkError(
            "print() expects exactly 1 argument at line {}".format(current_line),
            line=current_line)
    print(args[0])
    return args[0]


def _builtin_len(args, current_line):
    if len(args) != 1:
        raise SparkError(
            "len() expects exactly 1 argument at line {}".format(current_line),
            line=current_line)
    value = args[0]
    if isinstance(value, str):
        return len(value)
    raise SparkError(
        "len() expects a string at line {}".format(current_line),
        line=current_line)


def _builtin_str(args, current_line):
    if len(args) != 1:
        raise SparkError(
            "str() expects exactly 1 argument at line {}".format(current_line),
            line=current_line)
    return str(args[0])


def _builtin_int(args, current_line):
    if len(args) != 1:
        raise SparkError(
            "int() expects exactly 1 argument at line {}".format(current_line),
            line=current_line)
    value = args[0]
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        s = value.strip()
        if s.lstrip('-').isdigit():
            return int(s)
        raise SparkError(
            "int() cannot convert {!r} to an integer at line {}".format(value, current_line),
            line=current_line)
    raise SparkError(
        "int() expects an integer or string at line {}".format(current_line),
        line=current_line)


def _builtin_type(args, current_line):
    if len(args) != 1:
        raise SparkError(
            "type() expects exactly 1 argument at line {}".format(current_line),
            line=current_line)
    value = args[0]
    if value is None:
        return "null"
    if callable(value):
        return "function"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "string"
    return type(value).__name__


BUILTINS = {
    'print': _builtin_print,
    'len': _builtin_len,
    'str': _builtin_str,
    'int': _builtin_int,
    'type': _builtin_type,
}


# ---------------------------------------------------------------------------
# AST node classes (simple value nodes)
# ---------------------------------------------------------------------------

class NumberNode(Node):
    def __init__(self, value):
        super().__init__()
        self.value = value


class StringNode(Node):
    def __init__(self, value):
        super().__init__()
        self.value = value


class IdentifierNode(Node):
    def __init__(self, name):
        super().__init__()
        self.name = name


class BoolNode(Node):
    def __init__(self, value):
        super().__init__()
        self.value = value


class NullNode(Node):
    def __init__(self):
        super().__init__()


# ---------------------------------------------------------------------------
# Environment (lexical scoping with parent chain for closures)
# ---------------------------------------------------------------------------

class Environment:
    def __init__(self, parent=None):
        self.variables = {}
        self.fns = {}
        self.parent = parent

    def define(self, name, value):
        self.variables[name] = value

    def define_fn(self, name, fn_decl):
        self.fns[name] = fn_decl

    def lookup(self, name, current_line=None):
        env = self
        while env is not None:
            if name in env.variables:
                return env.variables[name]
            if name in env.fns:
                return env.fns[name]
            env = env.parent
        raise SparkError(
            "undefined variable: {} at line {}".format(name, current_line),
            line=current_line)

    def assign(self, name, value, current_line=None):
        """Mutate the first variable found in the scope chain."""
        env = self
        while env is not None:
            if name in env.variables:
                env.variables[name] = value
                return
            env = env.parent
        raise SparkError(
            "undefined variable: {} at line {}".format(name, current_line),
            line=current_line)


# ---------------------------------------------------------------------------
# Evaluator (tree-walking expression evaluator)
# ---------------------------------------------------------------------------

class Evaluator:
    def __init__(self, env):
        self.env = env
        self.current_line = None
        self._body_scope = None
        self._current_fn = None

    # ---- statement evaluation ----

    def run(self, program):
        for stmt in program.body:
            self.evaluate(stmt)

    def evaluate(self, node):
        line = getattr(node, 'line', None)
        if line is not None:
            self.current_line = line
        if isinstance(node, IfStmt):
            return self.eval_if(node)
        if isinstance(node, WhileStmt):
            return self.eval_while(node)
        if isinstance(node, FnDecl):
            self.env.define_fn(node.name, node)
            node.env = self.env
            return None
        if isinstance(node, LetStmt):
            self.eval_let(node)
            return None
        if isinstance(node, AssignStmt):
            self.eval_assign(node)
            return None
        if isinstance(node, PrintStmt):
            self.eval_print(node)
            return None
        if isinstance(node, ExprStmt):
            self.eval_expr(node.expr)
            return None
        if isinstance(node, ReturnStmt):
            value = None
            if node.expr is not None:
                value = self.eval_expr(node.expr)
            raise ReturnException(value)
        if isinstance(node, BreakStmt):
            raise BreakException()
        if isinstance(node, ContinueStmt):
            raise ContinueException()
        raise RuntimeError("unknown statement node: {}".format(type(node).__name__))

    def eval_if(self, node):
        cond = self.eval_expr(node.cond)
        if cond:
            body = node.body
            if body:
                for stmt in body:
                    self.evaluate(stmt)
                return None
            return None
        if node.else_if is not None:
            return self.evaluate(node.else_if)
        if node.else_body is not None:
            body = node.else_body
            if body:
                for stmt in body:
                    self.evaluate(stmt)
                return None
        return None

    def eval_while(self, node):
        while True:
            cond = self.eval_expr(node.cond)
            if not cond:
                break
            body = node.body
            if body:
                try:
                    for stmt in body:
                        self.evaluate(stmt)
                except ContinueException:
                    continue
                except BreakException:
                    break
            else:
                break
        return None

    def eval_let(self, node):
        value = self.eval_expr(node.expr)
        self.env.define(node.name, value)

    def eval_assign(self, node):
        value = self.eval_expr(node.expr)
        self.env.assign(node.name, value)

    def eval_print(self, node):
        value = self.eval_expr(node.expr)
        print(value)

    # ---- expression evaluation ----

    def eval_expr(self, node):
        if isinstance(node, NumberNode):
            return node.value
        if isinstance(node, StringNode):
            return node.value
        if isinstance(node, BoolNode):
            return node.value
        if isinstance(node, NullNode):
            return None
        if isinstance(node, IdentifierNode):
            return self.eval_identifier(node)
        if isinstance(node, BinaryOpNode):
            return self.eval_binary(node)
        if isinstance(node, UnaryOpNode):
            return self.eval_unary(node)
        if isinstance(node, FnCall):
            return self.eval_call(node)
        raise RuntimeError("cannot evaluate expression node: {}".format(type(node).__name__))

    def eval_identifier(self, node):
        name = node.name
        env = self.env
        while env is not None:
            if name in env.variables:
                return env.variables[name]
            if name in env.fns:
                return env.fns[name]
            env = env.parent
        raise SparkError(
            "undefined variable: {} at line {}".format(name, self.current_line),
            line=self.current_line)

    def eval_binary(self, node):
        left = self.eval_expr(node.left)
        op = node.op.value
        if op == 'and':
            if not left:
                return False
            return bool(self.eval_expr(node.right))
        if op == 'or':
            if left:
                return True
            return bool(self.eval_expr(node.right))
        right = self.eval_expr(node.right)
        if op == '+':
            return self._add(left, right)
        if op == '-':
            return self._subtract(left, right)
        if op == '*':
            return self._multiply(left, right)
        if op == '/':
            return self._divide(left, right)
        if op == '%':
            return self._modulo(left, right)
        if op == '**':
            return self._power(left, right)
        if op == '==':
            return left == right
        if op == '!=':
            return left != right
        if op in ('<', '>', '<=', '>='):
            return self._compare(op, left, right)
        raise RuntimeError("unknown operator {!r} at line {}".format(op, self.current_line))

    def _add(self, left, right):
        if isinstance(left, str) and isinstance(right, str):
            return left + right
        if isinstance(left, str) and isinstance(right, (int, float)):
            return left + str(right)
        if isinstance(left, (int, float)) and isinstance(right, str):
            return str(left) + right
        if isinstance(left, (int, float)) and isinstance(right, (int, float)):
            return left + right
        raise SparkError(
            "type mismatch: {} + {} at line {}".format(
                type(left).__name__, type(right).__name__, self.current_line),
            line=self.current_line)

    def _subtract(self, left, right):
        if isinstance(left, (int, float)) and isinstance(right, (int, float)):
            return left - right
        raise SparkError(
            "type mismatch: {} - {} at line {}".format(
                type(left).__name__, type(right).__name__, self.current_line),
            line=self.current_line)

    def _multiply(self, left, right):
        if isinstance(left, (int, float)) and isinstance(right, (int, float)):
            return left * right
        raise SparkError(
            "type mismatch: {} * {} at line {}".format(
                type(left).__name__, type(right).__name__, self.current_line),
            line=self.current_line)

    def _divide(self, left, right):
        if isinstance(left, (int, float)) and isinstance(right, (int, float)):
            if right == 0:
                raise SparkError(
                    "division by zero at line {}".format(self.current_line),
                    line=self.current_line)
            return left / right
        raise SparkError(
            "type mismatch: cannot divide {} by {} at line {}".format(
                type(left).__name__, type(right).__name__, self.current_line),
            line=self.current_line)

    def _modulo(self, left, right):
        if isinstance(left, (int, float)) and isinstance(right, (int, float)):
            if right == 0:
                raise SparkError(
                    "modulo by zero at line {}".format(self.current_line),
                    line=self.current_line)
            return left % right
        raise SparkError(
            "type mismatch: cannot modulo {} by {} at line {}".format(
                type(left).__name__, type(right).__name__, self.current_line),
            line=self.current_line)

    def _power(self, left, right):
        if isinstance(left, (int, float)) and isinstance(right, (int, float)):
            return left ** right
        raise SparkError(
            "type mismatch: cannot raise {} to power of {} at line {}".format(
                type(left).__name__, type(right).__name__, self.current_line),
            line=self.current_line)

    def _compare(self, op, left, right):
        if isinstance(left, (int, float)) and isinstance(right, (int, float)):
            if op == '<':
                return left < right
            if op == '>':
                return left > right
            if op == '<=':
                return left <= right
            if op == '>=':
                return left >= right
        if isinstance(left, str) and isinstance(right, str):
            if op == '<':
                return left < right
            if op == '>':
                return left > right
            if op == '<=':
                return left <= right
            if op == '>=':
                return left >= right
        raise SparkError(
            "type mismatch: cannot compare {} and {} at line {}".format(
                type(left).__name__, type(right).__name__, self.current_line),
            line=self.current_line)

    def eval_unary(self, node):
        op = node.op.value
        operand = self.eval_expr(node.operand)
        if op == '-':
            if isinstance(operand, (int, float)):
                return -operand
            raise SparkError(
                "type mismatch: cannot negate {} at line {}".format(
                    type(operand).__name__, self.current_line),
                line=self.current_line)
        if op == '+':
            return operand
        if op == 'not':
            return not operand
        raise RuntimeError("unknown unary operator {!r} at line {}".format(op, self.current_line))

    def eval_call(self, node):
        name = node.name
        args = [self.eval_expr(a) for a in node.args]
        if name in BUILTINS:
            return BUILTINS[name](args, self.current_line)
        fn = self.env.lookup(name)
        if len(fn.params) != len(args):
            raise SparkError(
                "function {} expects {} arguments but got {} at line {}".format(
                    name, len(fn.params), len(args), self.current_line),
                line=self.current_line)
        original = self.env
        original_body_scope = self._body_scope
        original_current_fn = self._current_fn
        if self._current_fn is not None and self._current_fn is fn:
            parent = self._body_scope
        else:
            parent = fn.env
        new_env = Environment(parent=parent)
        for param, arg in zip(fn.params, args):
            new_env.define(param, arg)
        self.env = new_env
        self._body_scope = new_env
        self._current_fn = fn
        try:
            return self.evaluate_fn(fn)
        except ReturnException as e:
            return e.value
        finally:
            self.env = original
            self._body_scope = original_body_scope
            self._current_fn = original_current_fn

    def evaluate_fn(self, fn_decl):
        for stmt in fn_decl.body:
            self.evaluate(stmt)
        return None


# ---------------------------------------------------------------------------
# Interpreter (statement-level execution)
# ---------------------------------------------------------------------------

class Interpreter:
    def __init__(self, env):
        self.env = env
        self.evaluator = Evaluator(env)

    def run(self, program):
        self.evaluator.run(program)


# ---------------------------------------------------------------------------
# REPL (interactive Read-Eval-Print loop)
# ---------------------------------------------------------------------------

class REPL:
    def __init__(self, interpreter):
        self.interpreter = interpreter

    def run(self):
        print("SparkLang REPL -- type 'quit' to leave the REPL.")
        print("Type a program, then press Enter. Multi-line programs are supported.")
        while True:
            try:
                line = input(">>> ")
            except (EOFError, KeyboardInterrupt):
                print()
                return
            if line.strip() in ('quit', 'exit', 'q'):
                print("Goodbye!")
                return
            if not line.strip():
                continue
            if self._has_unclosed(line):
                print("Unclosed braces/parentheses. Continue entering code.")
                continue
            try:
                tokens = Lexer(line).tokenize()
            except SparkError as e:
                self._report_error(e)
                continue
            try:
                ast = Parser(tokens).parse()
            except SparkError as e:
                self._report_error(e)
                continue
            try:
                self.interpreter.run(ast)
            except SparkError as e:
                self._report_error(e)
            except BreakException:
                pass
            except ContinueException:
                pass

    def _has_unclosed(self, line):
        depth = 0
        for ch in line:
            if ch in ('{', '('):
                depth += 1
            elif ch in ('}', ')'):
                depth -= 1
        return depth > 0

    def _report_error(self, e):
        print("Error: {}".format(e))


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    env = Environment()
    interpreter = Interpreter(env)
    REPL(interpreter).run()
