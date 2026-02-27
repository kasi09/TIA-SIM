"""
SCL Lexer - Tokenizes SCL source code into a stream of tokens.

Handles all SCL language constructs including TIME literals,
hex literals, quoted identifiers, and block/line comments.
"""

import re
from dataclasses import dataclass
from enum import Enum, auto
from typing import Optional


class TokenType(Enum):
    # Keywords - Block structure
    FUNCTION_BLOCK = auto()
    END_FUNCTION_BLOCK = auto()
    FUNCTION = auto()
    END_FUNCTION = auto()
    ORGANIZATION_BLOCK = auto()
    END_ORGANIZATION_BLOCK = auto()
    DATA_BLOCK = auto()
    END_DATA_BLOCK = auto()
    TYPE = auto()
    END_TYPE = auto()
    # Keywords - Variable sections
    VAR_INPUT = auto()
    VAR_OUTPUT = auto()
    VAR_IN_OUT = auto()
    VAR_TEMP = auto()
    VAR_GLOBAL = auto()
    VAR = auto()
    VAR_RETAIN = auto()
    END_VAR = auto()
    STRUCT = auto()
    END_STRUCT = auto()
    CONSTANT = auto()
    # Keywords - Control flow
    IF = auto()
    THEN = auto()
    ELSIF = auto()
    ELSE = auto()
    END_IF = auto()
    FOR = auto()
    TO = auto()
    BY = auto()
    DO = auto()
    END_FOR = auto()
    WHILE = auto()
    END_WHILE = auto()
    REPEAT = auto()
    UNTIL = auto()
    END_REPEAT = auto()
    CASE = auto()
    OF = auto()
    END_CASE = auto()
    BEGIN = auto()
    RETURN = auto()
    EXIT = auto()
    CONTINUE = auto()
    REGION = auto()
    END_REGION = auto()
    # Keywords - Operators
    AND = auto()
    OR = auto()
    XOR = auto()
    NOT = auto()
    MOD = auto()
    # Keywords - Literals
    TRUE = auto()
    FALSE = auto()
    # Keywords - Other
    VERSION = auto()
    ARRAY = auto()
    REF_TO = auto()
    INTERFACE = auto()
    END_INTERFACE = auto()
    # Operators
    ASSIGN = auto()       # :=
    ARROW = auto()        # =>
    COLON = auto()        # :
    SEMICOLON = auto()    # ;
    COMMA = auto()        # ,
    DOT = auto()          # .
    DOTDOT = auto()       # ..
    HASH = auto()         # #
    LPAREN = auto()       # (
    RPAREN = auto()       # )
    LBRACKET = auto()     # [
    RBRACKET = auto()     # ]
    PLUS = auto()         # +
    MINUS = auto()        # -
    STAR = auto()         # *
    POWER = auto()        # **
    SLASH = auto()        # /
    EQ = auto()           # =
    NEQ = auto()          # <>
    LT = auto()           # <
    GT = auto()           # >
    LE = auto()           # <=
    GE = auto()           # >=
    # Literals
    INTEGER = auto()
    REAL = auto()
    STRING_LIT = auto()
    TIME_LIT = auto()
    HEX_LIT = auto()
    # Identifiers
    IDENT = auto()
    QUOTED_IDENT = auto()  # "BlockName"
    ADDRESS = auto()       # %I0.0, %QW10, %MD20
    # Special
    PRAGMA = auto()
    NEWLINE = auto()
    EOF = auto()


@dataclass
class Token:
    type: TokenType
    value: str
    line: int
    col: int


# Multi-word keywords (must be checked before single words)
_COMPOUND_KEYWORDS = {
    "FUNCTION_BLOCK": TokenType.FUNCTION_BLOCK,
    "END_FUNCTION_BLOCK": TokenType.END_FUNCTION_BLOCK,
    "END_FUNCTION": TokenType.END_FUNCTION,
    "ORGANIZATION_BLOCK": TokenType.ORGANIZATION_BLOCK,
    "END_ORGANIZATION_BLOCK": TokenType.END_ORGANIZATION_BLOCK,
    "DATA_BLOCK": TokenType.DATA_BLOCK,
    "END_DATA_BLOCK": TokenType.END_DATA_BLOCK,
    "END_TYPE": TokenType.END_TYPE,
    "VAR_INPUT": TokenType.VAR_INPUT,
    "VAR_OUTPUT": TokenType.VAR_OUTPUT,
    "VAR_IN_OUT": TokenType.VAR_IN_OUT,
    "VAR_TEMP": TokenType.VAR_TEMP,
    "VAR_GLOBAL": TokenType.VAR_GLOBAL,
    "VAR_RETAIN": TokenType.VAR_RETAIN,
    "END_VAR": TokenType.END_VAR,
    "END_STRUCT": TokenType.END_STRUCT,
    "END_IF": TokenType.END_IF,
    "END_FOR": TokenType.END_FOR,
    "END_WHILE": TokenType.END_WHILE,
    "END_REPEAT": TokenType.END_REPEAT,
    "END_CASE": TokenType.END_CASE,
    "END_REGION": TokenType.END_REGION,
    "REF_TO": TokenType.REF_TO,
    "END_INTERFACE": TokenType.END_INTERFACE,
}

_SINGLE_KEYWORDS = {
    "FUNCTION": TokenType.FUNCTION,
    "TYPE": TokenType.TYPE,
    "VAR": TokenType.VAR,
    "STRUCT": TokenType.STRUCT,
    "CONSTANT": TokenType.CONSTANT,
    "IF": TokenType.IF,
    "THEN": TokenType.THEN,
    "ELSIF": TokenType.ELSIF,
    "ELSE": TokenType.ELSE,
    "FOR": TokenType.FOR,
    "TO": TokenType.TO,
    "BY": TokenType.BY,
    "DO": TokenType.DO,
    "WHILE": TokenType.WHILE,
    "REPEAT": TokenType.REPEAT,
    "UNTIL": TokenType.UNTIL,
    "CASE": TokenType.CASE,
    "OF": TokenType.OF,
    "BEGIN": TokenType.BEGIN,
    "RETURN": TokenType.RETURN,
    "EXIT": TokenType.EXIT,
    "CONTINUE": TokenType.CONTINUE,
    "REGION": TokenType.REGION,
    "AND": TokenType.AND,
    "OR": TokenType.OR,
    "XOR": TokenType.XOR,
    "NOT": TokenType.NOT,
    "MOD": TokenType.MOD,
    "TRUE": TokenType.TRUE,
    "FALSE": TokenType.FALSE,
    "VERSION": TokenType.VERSION,
    "ARRAY": TokenType.ARRAY,
    "INTERFACE": TokenType.INTERFACE,
}


class Lexer:
    """Tokenizes SCL source code."""

    def __init__(self, source: str):
        self._source = source
        self._pos = 0
        self._line = 1
        self._col = 1
        self._tokens: list[Token] = []

    def tokenize(self) -> list[Token]:
        """Tokenize the entire source and return token list."""
        self._tokens = []
        while self._pos < len(self._source):
            self._skip_whitespace()
            if self._pos >= len(self._source):
                break

            ch = self._source[self._pos]

            # Line comment
            if ch == '/' and self._peek(1) == '/':
                self._skip_line_comment()
                continue

            # Block comment
            if ch == '(' and self._peek(1) == '*':
                self._skip_block_comment()
                continue

            # Pragma
            if ch == '{':
                self._read_pragma()
                continue

            # Newline
            if ch == '\n':
                self._advance()
                continue
            if ch == '\r':
                self._advance()
                if self._pos < len(self._source) and self._source[self._pos] == '\n':
                    self._advance()
                continue

            # String literal
            if ch == "'":
                self._read_string("'")
                continue

            # Quoted identifier or string
            if ch == '"':
                self._read_quoted_ident()
                continue

            # Address (%I0.0, %QW10)
            if ch == '%':
                self._read_address()
                continue

            # Number or TIME literal
            if ch.isdigit():
                self._read_number()
                continue

            # Identifier or keyword (including # prefix)
            if ch == '#':
                self._read_hash_ident()
                continue

            if ch.isalpha() or ch == '_':
                self._read_ident_or_keyword()
                continue

            # Operators
            self._read_operator()

        self._tokens.append(Token(TokenType.EOF, "", self._line, self._col))
        return self._tokens

    # ── Character Helpers ────────────────────────────────────────────────────

    def _peek(self, offset: int = 0) -> str:
        pos = self._pos + offset
        if pos < len(self._source):
            return self._source[pos]
        return '\0'

    def _advance(self) -> str:
        ch = self._source[self._pos]
        self._pos += 1
        if ch == '\n':
            self._line += 1
            self._col = 1
        else:
            self._col += 1
        return ch

    def _add_token(self, type: TokenType, value: str, line: int, col: int):
        self._tokens.append(Token(type, value, line, col))

    # ── Skippers ─────────────────────────────────────────────────────────────

    def _skip_whitespace(self):
        while self._pos < len(self._source) and self._source[self._pos] in (' ', '\t'):
            self._advance()

    def _skip_line_comment(self):
        while self._pos < len(self._source) and self._source[self._pos] != '\n':
            self._advance()

    def _skip_block_comment(self):
        self._advance()  # (
        self._advance()  # *
        while self._pos < len(self._source) - 1:
            if self._source[self._pos] == '*' and self._source[self._pos + 1] == ')':
                self._advance()  # *
                self._advance()  # )
                return
            self._advance()
        # Unterminated - skip rest
        self._pos = len(self._source)

    # ── Readers ──────────────────────────────────────────────────────────────

    def _read_pragma(self):
        start_line, start_col = self._line, self._col
        result = ""
        self._advance()  # {
        while self._pos < len(self._source) and self._source[self._pos] != '}':
            result += self._advance()
        if self._pos < len(self._source):
            self._advance()  # }
        self._add_token(TokenType.PRAGMA, result.strip(), start_line, start_col)

    def _read_string(self, quote: str):
        start_line, start_col = self._line, self._col
        self._advance()  # opening quote
        result = ""
        while self._pos < len(self._source) and self._source[self._pos] != quote:
            result += self._advance()
        if self._pos < len(self._source):
            self._advance()  # closing quote
        self._add_token(TokenType.STRING_LIT, result, start_line, start_col)

    def _read_quoted_ident(self):
        start_line, start_col = self._line, self._col
        self._advance()  # "
        result = ""
        while self._pos < len(self._source) and self._source[self._pos] != '"':
            result += self._advance()
        if self._pos < len(self._source):
            self._advance()  # "
        self._add_token(TokenType.QUOTED_IDENT, result, start_line, start_col)

    def _read_address(self):
        start_line, start_col = self._line, self._col
        result = self._advance()  # %
        while self._pos < len(self._source) and (self._source[self._pos].isalnum() or self._source[self._pos] == '.'):
            result += self._advance()
        self._add_token(TokenType.ADDRESS, result, start_line, start_col)

    def _read_number(self):
        start_line, start_col = self._line, self._col
        result = ""

        # Check for hex literal: 16#...
        if self._source[self._pos].isdigit():
            # Collect digits
            while self._pos < len(self._source) and self._source[self._pos].isdigit():
                result += self._advance()

            # Check for 16# hex
            if self._pos < len(self._source) and self._source[self._pos] == '#':
                base = int(result)
                result += self._advance()  # #
                while self._pos < len(self._source) and (self._source[self._pos].isalnum() or self._source[self._pos] == '_'):
                    result += self._advance()
                self._add_token(TokenType.HEX_LIT, result, start_line, start_col)
                return

            # Check for real number (has decimal point)
            if self._pos < len(self._source) and self._source[self._pos] == '.':
                # Check it's not .. (range)
                if self._pos + 1 < len(self._source) and self._source[self._pos + 1] == '.':
                    self._add_token(TokenType.INTEGER, result, start_line, start_col)
                    return
                result += self._advance()  # .
                while self._pos < len(self._source) and self._source[self._pos].isdigit():
                    result += self._advance()
                # Scientific notation
                if self._pos < len(self._source) and self._source[self._pos] in ('e', 'E'):
                    result += self._advance()
                    if self._pos < len(self._source) and self._source[self._pos] in ('+', '-'):
                        result += self._advance()
                    while self._pos < len(self._source) and self._source[self._pos].isdigit():
                        result += self._advance()
                self._add_token(TokenType.REAL, result, start_line, start_col)
                return

            self._add_token(TokenType.INTEGER, result, start_line, start_col)

    def _read_hash_ident(self):
        start_line, start_col = self._line, self._col
        self._advance()  # #
        name = ""
        while self._pos < len(self._source) and (self._source[self._pos].isalnum() or self._source[self._pos] == '_'):
            name += self._advance()
        self._add_token(TokenType.HASH, name, start_line, start_col)

    def _read_ident_or_keyword(self):
        start_line, start_col = self._line, self._col
        result = ""
        while self._pos < len(self._source) and (self._source[self._pos].isalnum() or self._source[self._pos] == '_'):
            result += self._advance()

        upper = result.upper()

        # Check for TIME literal: T#5s, LT#100ms
        if upper in ('T', 'LT') and self._pos < len(self._source) and self._source[self._pos] == '#':
            result += self._advance()  # #
            while self._pos < len(self._source) and (self._source[self._pos].isalnum() or self._source[self._pos] in ('_', '.')):
                result += self._advance()
            self._add_token(TokenType.TIME_LIT, result, start_line, start_col)
            return

        # Check for compound keywords (VAR_INPUT, END_IF, etc.)
        # Look ahead for underscore-connected keywords
        if self._pos < len(self._source) and self._source[self._pos] == '_':
            saved_pos = self._pos
            saved_line = self._line
            saved_col = self._col
            compound = result + self._advance()  # _
            while self._pos < len(self._source) and (self._source[self._pos].isalnum() or self._source[self._pos] == '_'):
                compound += self._advance()

            compound_upper = compound.upper()
            if compound_upper in _COMPOUND_KEYWORDS:
                self._add_token(_COMPOUND_KEYWORDS[compound_upper], compound, start_line, start_col)
                return
            else:
                # Not a compound keyword - restore and treat as identifier
                self._pos = saved_pos
                self._line = saved_line
                self._col = saved_col

        # Single keywords
        if upper in _COMPOUND_KEYWORDS:
            self._add_token(_COMPOUND_KEYWORDS[upper], result, start_line, start_col)
        elif upper in _SINGLE_KEYWORDS:
            self._add_token(_SINGLE_KEYWORDS[upper], result, start_line, start_col)
        else:
            self._add_token(TokenType.IDENT, result, start_line, start_col)

    def _read_operator(self):
        start_line, start_col = self._line, self._col
        ch = self._advance()

        if ch == ':':
            if self._pos < len(self._source) and self._source[self._pos] == '=':
                self._advance()
                self._add_token(TokenType.ASSIGN, ":=", start_line, start_col)
            else:
                self._add_token(TokenType.COLON, ":", start_line, start_col)
        elif ch == '=':
            if self._pos < len(self._source) and self._source[self._pos] == '>':
                self._advance()
                self._add_token(TokenType.ARROW, "=>", start_line, start_col)
            else:
                self._add_token(TokenType.EQ, "=", start_line, start_col)
        elif ch == '<':
            if self._pos < len(self._source) and self._source[self._pos] == '>':
                self._advance()
                self._add_token(TokenType.NEQ, "<>", start_line, start_col)
            elif self._pos < len(self._source) and self._source[self._pos] == '=':
                self._advance()
                self._add_token(TokenType.LE, "<=", start_line, start_col)
            else:
                self._add_token(TokenType.LT, "<", start_line, start_col)
        elif ch == '>':
            if self._pos < len(self._source) and self._source[self._pos] == '=':
                self._advance()
                self._add_token(TokenType.GE, ">=", start_line, start_col)
            else:
                self._add_token(TokenType.GT, ">", start_line, start_col)
        elif ch == '.':
            if self._pos < len(self._source) and self._source[self._pos] == '.':
                self._advance()
                self._add_token(TokenType.DOTDOT, "..", start_line, start_col)
            else:
                self._add_token(TokenType.DOT, ".", start_line, start_col)
        elif ch == ';':
            self._add_token(TokenType.SEMICOLON, ";", start_line, start_col)
        elif ch == ',':
            self._add_token(TokenType.COMMA, ",", start_line, start_col)
        elif ch == '(':
            self._add_token(TokenType.LPAREN, "(", start_line, start_col)
        elif ch == ')':
            self._add_token(TokenType.RPAREN, ")", start_line, start_col)
        elif ch == '[':
            self._add_token(TokenType.LBRACKET, "[", start_line, start_col)
        elif ch == ']':
            self._add_token(TokenType.RBRACKET, "]", start_line, start_col)
        elif ch == '+':
            self._add_token(TokenType.PLUS, "+", start_line, start_col)
        elif ch == '-':
            self._add_token(TokenType.MINUS, "-", start_line, start_col)
        elif ch == '*':
            if self._pos < len(self._source) and self._source[self._pos] == '*':
                self._advance()
                self._add_token(TokenType.POWER, "**", start_line, start_col)
            else:
                self._add_token(TokenType.STAR, "*", start_line, start_col)
        elif ch == '/':
            self._add_token(TokenType.SLASH, "/", start_line, start_col)
        # Skip unknown characters
