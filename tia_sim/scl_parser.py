"""
SCL Parser - Recursive descent parser producing AST from token stream.

Parses all SCL block types, variable sections, statements and expressions.
"""

from typing import Any, Optional
from .scl_lexer import Lexer, Token, TokenType
from .scl_ast import *


class ParseError(Exception):
    def __init__(self, message: str, token: Token = None):
        self.token = token
        loc = f" at line {token.line}:{token.col}" if token else ""
        super().__init__(f"{message}{loc}")


class Parser:
    """Recursive descent parser for SCL."""

    def __init__(self, tokens: list[Token]):
        self._tokens = tokens
        self._pos = 0

    # ── Token access ─────────────────────────────────────────────────────────

    def _current(self) -> Token:
        if self._pos < len(self._tokens):
            return self._tokens[self._pos]
        return self._tokens[-1]  # EOF

    def _peek(self, offset: int = 0) -> Token:
        pos = self._pos + offset
        if pos < len(self._tokens):
            return self._tokens[pos]
        return self._tokens[-1]

    def _advance(self) -> Token:
        tok = self._current()
        self._pos += 1
        return tok

    def _expect(self, *types: TokenType) -> Token:
        tok = self._current()
        if tok.type not in types:
            expected = " or ".join(t.name for t in types)
            raise ParseError(f"Expected {expected}, got {tok.type.name} ('{tok.value}')", tok)
        return self._advance()

    def _match(self, *types: TokenType) -> Optional[Token]:
        if self._current().type in types:
            return self._advance()
        return None

    def _at(self, *types: TokenType) -> bool:
        return self._current().type in types

    def _skip_semicolons(self):
        while self._match(TokenType.SEMICOLON):
            pass

    def _skip_newlines(self):
        while self._match(TokenType.NEWLINE):
            pass

    # ── Program ──────────────────────────────────────────────────────────────

    def parse(self) -> Program:
        """Parse the entire token stream into a Program."""
        blocks = []
        while not self._at(TokenType.EOF):
            self._skip_semicolons()
            if self._at(TokenType.EOF):
                break

            block = self._parse_block()
            if block:
                blocks.append(block)
            else:
                # Skip unknown tokens
                self._advance()

        return Program(blocks=blocks)

    def _parse_block(self):
        """Parse a top-level block declaration."""
        tok = self._current()

        if tok.type == TokenType.FUNCTION_BLOCK:
            return self._parse_function_block()
        elif tok.type == TokenType.FUNCTION:
            return self._parse_function()
        elif tok.type == TokenType.ORGANIZATION_BLOCK:
            return self._parse_org_block()
        elif tok.type == TokenType.DATA_BLOCK:
            return self._parse_data_block()
        elif tok.type == TokenType.TYPE:
            return self._parse_type_decl()
        elif tok.type == TokenType.PRAGMA:
            self._advance()  # Skip pragmas between blocks
            return None
        elif tok.type == TokenType.VERSION:
            self._advance()  # Skip standalone VERSION
            self._match(TokenType.COLON)
            self._advance()  # version number
            return None

        return None

    # ── Block Declarations ───────────────────────────────────────────────────

    def _parse_function_block(self) -> FunctionBlockDecl:
        tok = self._current()
        self._expect(TokenType.FUNCTION_BLOCK)
        name = self._expect(TokenType.QUOTED_IDENT).value
        self._skip_semicolons()

        version, comment = self._parse_block_header()
        var_sections = self._parse_var_sections()

        body = []
        if self._match(TokenType.BEGIN):
            body = self._parse_body()

        self._expect(TokenType.END_FUNCTION_BLOCK)
        self._skip_semicolons()

        return FunctionBlockDecl(name=name, var_sections=var_sections,
                                 body=body, version=version, comment=comment,
                                 line=tok.line, col=tok.col)

    def _parse_function(self) -> FunctionDecl:
        tok = self._current()
        self._expect(TokenType.FUNCTION)
        name = self._expect(TokenType.QUOTED_IDENT).value

        return_type = None
        if self._match(TokenType.COLON):
            return_type = self._parse_type_ref()

        self._skip_semicolons()
        version, comment = self._parse_block_header()
        var_sections = self._parse_var_sections()

        body = []
        if self._match(TokenType.BEGIN):
            body = self._parse_body()

        self._expect(TokenType.END_FUNCTION)
        self._skip_semicolons()

        return FunctionDecl(name=name, return_type=return_type,
                            var_sections=var_sections, body=body,
                            version=version, comment=comment,
                            line=tok.line, col=tok.col)

    def _parse_org_block(self) -> OrgBlockDecl:
        tok = self._current()
        self._expect(TokenType.ORGANIZATION_BLOCK)
        name = self._expect(TokenType.QUOTED_IDENT).value
        self._skip_semicolons()

        version, comment = self._parse_block_header()
        var_sections = self._parse_var_sections()

        body = []
        if self._match(TokenType.BEGIN):
            body = self._parse_body()

        self._expect(TokenType.END_ORGANIZATION_BLOCK)
        self._skip_semicolons()

        return OrgBlockDecl(name=name, var_sections=var_sections,
                            body=body, version=version, comment=comment,
                            line=tok.line, col=tok.col)

    def _parse_data_block(self) -> DataBlockDecl:
        tok = self._current()
        self._expect(TokenType.DATA_BLOCK)
        name = self._expect(TokenType.QUOTED_IDENT).value
        self._skip_semicolons()

        version, comment = self._parse_block_header()

        # Check for instance DB: "FB_Name" after header
        fb_type = ""
        if self._at(TokenType.QUOTED_IDENT):
            fb_type = self._advance().value
            self._skip_semicolons()

        var_sections = self._parse_var_sections()

        body = []
        if self._match(TokenType.BEGIN):
            body = self._parse_db_body()

        self._expect(TokenType.END_DATA_BLOCK)
        self._skip_semicolons()

        return DataBlockDecl(name=name, fb_type=fb_type,
                             var_sections=var_sections, body=body,
                             version=version, comment=comment,
                             line=tok.line, col=tok.col)

    def _parse_type_decl(self):
        tok = self._current()
        self._expect(TokenType.TYPE)
        name = self._expect(TokenType.QUOTED_IDENT).value
        self._skip_semicolons()

        version = ""
        if self._at(TokenType.VERSION):
            self._advance()
            self._expect(TokenType.COLON)
            version = self._advance().value
            self._skip_semicolons()

        # ENUM: TYPE "Name" : (Val1, Val2, ...) := Default; END_TYPE
        if self._match(TokenType.COLON):
            if self._at(TokenType.LPAREN):
                self._advance()  # consume (
                members = []
                while not self._at(TokenType.RPAREN):
                    if self._at(TokenType.IDENT):
                        members.append(self._advance().value)
                    elif self._at(TokenType.COMMA):
                        self._advance()
                    else:
                        self._advance()  # skip unknown
                self._expect(TokenType.RPAREN)
                default_val = ""
                if self._match(TokenType.ASSIGN):
                    if self._at(TokenType.IDENT):
                        default_val = self._advance().value
                    else:
                        self._advance()
                self._skip_semicolons()
                self._expect(TokenType.END_TYPE)
                self._skip_semicolons()
                return EnumDecl(name=name, members=members,
                                default_value=default_val,
                                version=version,
                                line=tok.line, col=tok.col)
            else:
                # Unknown type alias - skip to END_TYPE
                while not self._at(TokenType.END_TYPE, TokenType.EOF):
                    self._advance()

        members = []
        if self._match(TokenType.STRUCT):
            self._skip_semicolons()
            while not self._at(TokenType.END_STRUCT):
                decl = self._parse_var_decl()
                if decl:
                    members.append(decl)
                self._skip_semicolons()
            self._expect(TokenType.END_STRUCT)
            self._skip_semicolons()

        self._expect(TokenType.END_TYPE)
        self._skip_semicolons()

        return TypeDecl(name=name, members=members, version=version,
                        line=tok.line, col=tok.col)

    # ── Block header (VERSION, pragmas, comments) ────────────────────────────

    def _parse_block_header(self) -> tuple[str, str]:
        version = ""
        comment = ""

        # Skip pragmas
        while self._match(TokenType.PRAGMA):
            self._skip_semicolons()

        # VERSION
        if self._at(TokenType.VERSION):
            self._advance()
            self._expect(TokenType.COLON)
            version = self._advance().value
            self._skip_semicolons()

        return version, comment

    # ── Variable Sections ────────────────────────────────────────────────────

    def _parse_var_sections(self) -> list[VarSection]:
        sections = []
        while True:
            section = self._try_parse_var_section()
            if section is None:
                break
            sections.append(section)
        return sections

    def _try_parse_var_section(self) -> Optional[VarSection]:
        section_map = {
            TokenType.VAR_INPUT: "Input",
            TokenType.VAR_OUTPUT: "Output",
            TokenType.VAR_IN_OUT: "InOut",
            TokenType.VAR_TEMP: "Temp",
            TokenType.VAR_GLOBAL: "Global",
            TokenType.VAR_RETAIN: "Static",
        }

        tok = self._current()

        if tok.type in section_map:
            section_type = section_map[tok.type]
            self._advance()
            self._skip_semicolons()
        elif tok.type == TokenType.VAR:
            self._advance()
            # Check for VAR CONSTANT
            if self._match(TokenType.CONSTANT):
                section_type = "Constant"
            else:
                section_type = "Static"
            self._skip_semicolons()
        elif tok.type == TokenType.STRUCT:
            self._advance()
            section_type = "Static"
            self._skip_semicolons()
        else:
            return None

        members = []
        while not self._at(TokenType.END_VAR, TokenType.END_STRUCT, TokenType.EOF):
            decl = self._parse_var_decl()
            if decl:
                members.append(decl)
            self._skip_semicolons()

        if self._at(TokenType.END_VAR):
            self._advance()
        elif self._at(TokenType.END_STRUCT):
            self._advance()
        self._skip_semicolons()

        return VarSection(section_type=section_type, members=members)

    def _parse_var_decl(self) -> Optional[VarDecl]:
        if not self._at(TokenType.IDENT, TokenType.HASH):
            return None

        v_tok = self._current()

        # Variable name
        if self._at(TokenType.HASH):
            self._advance()  # skip # in declarations (unusual but possible)
        name = self._expect(TokenType.IDENT).value

        self._expect(TokenType.COLON)

        # Type
        data_type = self._parse_type_ref_or_array()

        # Initial value
        initial = None
        if self._match(TokenType.ASSIGN):
            initial = self._parse_expression()

        self._match(TokenType.SEMICOLON)

        return VarDecl(name=name, data_type=data_type, initial_value=initial,
                       line=v_tok.line, col=v_tok.col)

    def _parse_type_ref_or_array(self) -> Any:
        if self._match(TokenType.ARRAY):
            self._expect(TokenType.LBRACKET)
            dims = []
            while True:
                lower_tok = self._advance()
                lower = int(lower_tok.value) if lower_tok.type == TokenType.INTEGER else 0
                self._expect(TokenType.DOTDOT)
                upper_tok = self._advance()
                upper = int(upper_tok.value) if upper_tok.type == TokenType.INTEGER else 0
                dims.append((lower, upper))
                if not self._match(TokenType.COMMA):
                    break
            self._expect(TokenType.RBRACKET)
            self._expect(TokenType.OF)
            elem_type = self._parse_type_ref()
            if len(dims) == 1:
                return ArrayType(lower=dims[0][0], upper=dims[0][1], element_type=elem_type)
            return MultiDimArrayType(dims=dims, element_type=elem_type)
        return self._parse_type_ref()

    def _parse_type_ref(self) -> TypeRef:
        if self._at(TokenType.QUOTED_IDENT):
            name = self._advance().value
            return TypeRef(name=name, is_quoted=True)
        tok = self._advance()
        # Handle STRING[n] - consume optional length specification (ignore length)
        if tok.value.upper() == 'STRING' and self._at(TokenType.LBRACKET):
            self._advance()  # [
            self._advance()  # n (length value)
            self._match(TokenType.RBRACKET)  # ]
        return TypeRef(name=tok.value)

    # ── Body (statements) ────────────────────────────────────────────────────

    def _parse_body(self) -> list:
        """Parse statements until END_* keyword."""
        stmts = []
        self._skip_semicolons()

        while not self._at_block_end():
            stmt = self._parse_statement()
            if stmt:
                stmts.append(stmt)
            self._skip_semicolons()

        return stmts

    def _parse_db_body(self) -> list:
        """Parse DB initial value assignments (simple: name := value;)."""
        stmts = []
        self._skip_semicolons()

        while not self._at(TokenType.END_DATA_BLOCK, TokenType.EOF):
            if self._at(TokenType.IDENT, TokenType.HASH):
                stmt = self._parse_assignment_or_call()
                if stmt:
                    stmts.append(stmt)
            else:
                self._advance()
            self._skip_semicolons()

        return stmts

    def _at_block_end(self) -> bool:
        return self._at(
            TokenType.END_FUNCTION_BLOCK, TokenType.END_FUNCTION,
            TokenType.END_ORGANIZATION_BLOCK, TokenType.END_DATA_BLOCK,
            TokenType.END_TYPE, TokenType.EOF,
        )

    # ── Statements ───────────────────────────────────────────────────────────

    def _parse_statement(self) -> Any:
        tok = self._current()

        if tok.type == TokenType.IF:
            return self._parse_if_stmt()
        elif tok.type == TokenType.CASE:
            return self._parse_case_stmt()
        elif tok.type == TokenType.FOR:
            return self._parse_for_stmt()
        elif tok.type == TokenType.WHILE:
            return self._parse_while_stmt()
        elif tok.type == TokenType.REPEAT:
            return self._parse_repeat_stmt()
        elif tok.type == TokenType.RETURN:
            self._advance()
            self._match(TokenType.SEMICOLON)
            return ReturnStmt(line=tok.line, col=tok.col)
        elif tok.type == TokenType.EXIT:
            self._advance()
            self._match(TokenType.SEMICOLON)
            return ExitStmt(line=tok.line, col=tok.col)
        elif tok.type == TokenType.CONTINUE:
            self._advance()
            self._match(TokenType.SEMICOLON)
            return ContinueStmt(line=tok.line, col=tok.col)
        elif tok.type == TokenType.REGION:
            return self._parse_region()
        elif tok.type == TokenType.SEMICOLON:
            self._advance()
            return EmptyStmt(line=tok.line, col=tok.col)
        elif tok.type in (TokenType.HASH, TokenType.IDENT, TokenType.QUOTED_IDENT, TokenType.ADDRESS):
            return self._parse_assignment_or_call()
        else:
            # Skip unknown
            self._advance()
            return None

    def _parse_if_stmt(self) -> IfStmt:
        tok = self._current()
        self._expect(TokenType.IF)
        condition = self._parse_expression()
        self._expect(TokenType.THEN)
        self._skip_semicolons()

        then_body = []
        while not self._at(TokenType.ELSIF, TokenType.ELSE, TokenType.END_IF, TokenType.EOF):
            stmt = self._parse_statement()
            if stmt:
                then_body.append(stmt)
            self._skip_semicolons()

        elsif_list = []
        while self._at(TokenType.ELSIF):
            ei_tok = self._current()
            self._advance()
            cond = self._parse_expression()
            self._expect(TokenType.THEN)
            self._skip_semicolons()
            body = []
            while not self._at(TokenType.ELSIF, TokenType.ELSE, TokenType.END_IF, TokenType.EOF):
                stmt = self._parse_statement()
                if stmt:
                    body.append(stmt)
                self._skip_semicolons()
            elsif_list.append(ElsIfClause(condition=cond, body=body,
                                          line=ei_tok.line, col=ei_tok.col))

        else_body = []
        if self._match(TokenType.ELSE):
            self._skip_semicolons()
            while not self._at(TokenType.END_IF, TokenType.EOF):
                stmt = self._parse_statement()
                if stmt:
                    else_body.append(stmt)
                self._skip_semicolons()

        self._expect(TokenType.END_IF)
        self._match(TokenType.SEMICOLON)

        return IfStmt(condition=condition, then_body=then_body,
                      elsif_list=elsif_list, else_body=else_body,
                      line=tok.line, col=tok.col)

    def _parse_case_stmt(self) -> CaseStmt:
        tok = self._current()
        self._expect(TokenType.CASE)
        expr = self._parse_expression()
        self._expect(TokenType.OF)
        self._skip_semicolons()

        cases = []
        else_body = []

        while not self._at(TokenType.END_CASE, TokenType.ELSE, TokenType.EOF):
            # Parse case labels: 0:, 10, 20:, -1:, etc.
            cb_tok = self._current()
            labels = []
            while (self._at(TokenType.INTEGER, TokenType.IDENT, TokenType.HEX_LIT) or
                   (self._at(TokenType.MINUS) and self._peek(1).type == TokenType.INTEGER)):
                negative = False
                if self._at(TokenType.MINUS):
                    self._advance()
                    negative = True
                label_tok = self._advance()
                if label_tok.type == TokenType.INTEGER:
                    val = int(label_tok.value)
                    labels.append(-val if negative else val)
                elif label_tok.type == TokenType.HEX_LIT:
                    labels.append(self._parse_hex_value(label_tok.value))
                else:
                    labels.append(label_tok.value)

                if self._match(TokenType.COMMA):
                    continue
                elif self._match(TokenType.DOTDOT):
                    # Range: 1..10
                    end_tok = self._advance()
                    # Store as tuple for ranges
                    labels[-1] = (labels[-1], int(end_tok.value))
                    if self._match(TokenType.COMMA):
                        continue

            self._expect(TokenType.COLON)
            self._skip_semicolons()

            body = []
            while not self._at(TokenType.ELSE, TokenType.END_CASE, TokenType.EOF):
                # Stop if next case label detected via lookahead
                if self._at(TokenType.INTEGER) and self._peek(1).type == TokenType.COLON:
                    break
                if self._at(TokenType.INTEGER) and self._peek(1).type == TokenType.COMMA:
                    break
                if self._at(TokenType.IDENT) and self._peek(1).type == TokenType.COLON:
                    break
                if self._at(TokenType.HEX_LIT) and self._peek(1).type == TokenType.COLON:
                    break
                # Negative case label: -N: or -N,
                if (self._at(TokenType.MINUS) and
                        self._peek(1).type == TokenType.INTEGER and
                        self._peek(2).type in (TokenType.COLON, TokenType.COMMA)):
                    break
                stmt = self._parse_statement()
                if stmt:
                    body.append(stmt)
                self._skip_semicolons()

            if labels:
                cases.append(CaseBranch(labels=labels, body=body,
                                        line=cb_tok.line, col=cb_tok.col))

        if self._match(TokenType.ELSE):
            self._skip_semicolons()
            while not self._at(TokenType.END_CASE, TokenType.EOF):
                stmt = self._parse_statement()
                if stmt:
                    else_body.append(stmt)
                self._skip_semicolons()

        self._expect(TokenType.END_CASE)
        self._match(TokenType.SEMICOLON)

        return CaseStmt(expr=expr, cases=cases, else_body=else_body,
                        line=tok.line, col=tok.col)

    def _parse_for_stmt(self) -> ForStmt:
        tok = self._current()
        self._expect(TokenType.FOR)

        # Loop variable
        # FOR #i := ... or FOR i := ...
        # HASH token already contains the name (e.g. Token(HASH, "i"))
        if self._at(TokenType.HASH):
            var_name = self._advance().value
        elif self._at(TokenType.IDENT):
            var_name = self._advance().value
        else:
            var_name = self._advance().value

        self._expect(TokenType.ASSIGN)
        start = self._parse_expression()
        self._expect(TokenType.TO)
        end = self._parse_expression()

        step = None
        if self._match(TokenType.BY):
            step = self._parse_expression()

        self._expect(TokenType.DO)
        self._skip_semicolons()

        body = []
        while not self._at(TokenType.END_FOR, TokenType.EOF):
            stmt = self._parse_statement()
            if stmt:
                body.append(stmt)
            self._skip_semicolons()

        self._expect(TokenType.END_FOR)
        self._match(TokenType.SEMICOLON)

        return ForStmt(var=var_name, start=start, end=end, step=step, body=body,
                       line=tok.line, col=tok.col)

    def _parse_while_stmt(self) -> WhileStmt:
        tok = self._current()
        self._expect(TokenType.WHILE)
        condition = self._parse_expression()
        self._expect(TokenType.DO)
        self._skip_semicolons()

        body = []
        while not self._at(TokenType.END_WHILE, TokenType.EOF):
            stmt = self._parse_statement()
            if stmt:
                body.append(stmt)
            self._skip_semicolons()

        self._expect(TokenType.END_WHILE)
        self._match(TokenType.SEMICOLON)

        return WhileStmt(condition=condition, body=body,
                         line=tok.line, col=tok.col)

    def _parse_repeat_stmt(self) -> RepeatStmt:
        tok = self._current()
        self._expect(TokenType.REPEAT)
        self._skip_semicolons()

        body = []
        while not self._at(TokenType.UNTIL, TokenType.EOF):
            stmt = self._parse_statement()
            if stmt:
                body.append(stmt)
            self._skip_semicolons()

        self._expect(TokenType.UNTIL)
        condition = self._parse_expression()
        self._expect(TokenType.END_REPEAT)
        self._match(TokenType.SEMICOLON)

        return RepeatStmt(body=body, condition=condition,
                          line=tok.line, col=tok.col)

    def _parse_region(self) -> list:
        """Parse REGION ... END_REGION (just execute body)."""
        self._expect(TokenType.REGION)
        # Skip region name (rest of line is treated as name)
        while not self._at(TokenType.SEMICOLON, TokenType.EOF) and not self._at_statement_start():
            if self._at_block_end() or self._at(TokenType.END_REGION):
                break
            self._advance()
        self._skip_semicolons()

        body = []
        while not self._at(TokenType.END_REGION, TokenType.EOF):
            stmt = self._parse_statement()
            if stmt:
                body.append(stmt)
            self._skip_semicolons()

        self._expect(TokenType.END_REGION)
        self._skip_semicolons()

        # Return body statements directly (REGION is just a folding marker)
        return body if len(body) == 1 else body

    def _at_statement_start(self) -> bool:
        return self._at(TokenType.IF, TokenType.FOR, TokenType.WHILE, TokenType.REPEAT,
                        TokenType.CASE, TokenType.RETURN, TokenType.EXIT, TokenType.CONTINUE,
                        TokenType.HASH, TokenType.QUOTED_IDENT, TokenType.IDENT)

    # ── Assignment or Call ───────────────────────────────────────────────────

    def _parse_assignment_or_call(self) -> Any:
        """Parse assignment (x := expr) or FB call (x(...))."""
        tok = self._current()
        target = self._parse_expression()

        # Check for assignment
        if self._match(TokenType.ASSIGN):
            value = self._parse_expression()
            self._match(TokenType.SEMICOLON)
            return AssignStmt(target=target, value=value,
                              line=tok.line, col=tok.col)

        # Check for FB call with parameters
        if self._match(TokenType.LPAREN):
            params = self._parse_call_params()
            self._expect(TokenType.RPAREN)
            self._match(TokenType.SEMICOLON)
            return FBCallStmt(instance=target, params=params,
                              line=tok.line, col=tok.col)

        self._match(TokenType.SEMICOLON)

        # Bare expression as statement (e.g. function call or FB call)
        if isinstance(target, (FunctionCall, FBCallStmt)):
            return target

        return AssignStmt(target=target, value=Literal(value=None),
                          line=tok.line, col=tok.col)

    def _parse_call_params(self) -> list[ParamAssign]:
        """Parse named parameters: Name := expr, Name => var."""
        params = []

        while not self._at(TokenType.RPAREN, TokenType.EOF):
            if not self._at(TokenType.IDENT, TokenType.HASH):
                break

            # Parameter name
            p_tok = self._current()
            name = ""
            if self._at(TokenType.HASH):
                # Skip hash in param names
                self._advance()

            if self._at(TokenType.IDENT):
                name = self._advance().value
            elif self._at(TokenType.HASH):
                name = self._advance().value  # Hash token has name as value
            else:
                break

            is_output = False
            if self._match(TokenType.ASSIGN):
                is_output = False
            elif self._match(TokenType.ARROW):
                is_output = True
            else:
                # This might be a positional argument or error
                break

            value = self._parse_expression()
            params.append(ParamAssign(name=name, value=value, is_output=is_output,
                                      line=p_tok.line, col=p_tok.col))

            if not self._match(TokenType.COMMA):
                break

        return params

    # ── Expressions ──────────────────────────────────────────────────────────

    def _parse_expression(self) -> Any:
        return self._parse_or_expr()

    def _parse_or_expr(self) -> Any:
        left = self._parse_xor_expr()
        while self._at(TokenType.OR):
            op_tok = self._advance()
            right = self._parse_xor_expr()
            left = BinaryExpr(op="OR", left=left, right=right,
                              line=op_tok.line, col=op_tok.col)
        return left

    def _parse_xor_expr(self) -> Any:
        left = self._parse_and_expr()
        while self._at(TokenType.XOR):
            op_tok = self._advance()
            right = self._parse_and_expr()
            left = BinaryExpr(op="XOR", left=left, right=right,
                              line=op_tok.line, col=op_tok.col)
        return left

    def _parse_and_expr(self) -> Any:
        left = self._parse_comparison()
        while self._at(TokenType.AND):
            op_tok = self._advance()
            right = self._parse_comparison()
            left = BinaryExpr(op="AND", left=left, right=right,
                              line=op_tok.line, col=op_tok.col)
        return left

    def _parse_comparison(self) -> Any:
        left = self._parse_addition()
        ops = {
            TokenType.EQ: "=", TokenType.NEQ: "<>",
            TokenType.LT: "<", TokenType.GT: ">",
            TokenType.LE: "<=", TokenType.GE: ">=",
        }
        while self._current().type in ops:
            op_tok = self._advance()
            op = ops[op_tok.type]
            right = self._parse_addition()
            left = BinaryExpr(op=op, left=left, right=right,
                              line=op_tok.line, col=op_tok.col)
        return left

    def _parse_addition(self) -> Any:
        left = self._parse_multiplication()
        while self._at(TokenType.PLUS, TokenType.MINUS):
            op_tok = self._advance()
            op = "+" if op_tok.type == TokenType.PLUS else "-"
            right = self._parse_multiplication()
            left = BinaryExpr(op=op, left=left, right=right,
                              line=op_tok.line, col=op_tok.col)
        return left

    def _parse_multiplication(self) -> Any:
        left = self._parse_power()
        while self._at(TokenType.STAR, TokenType.SLASH, TokenType.MOD):
            op_tok = self._advance()
            if op_tok.type == TokenType.STAR:
                op = "*"
            elif op_tok.type == TokenType.SLASH:
                op = "/"
            else:
                op = "MOD"
            right = self._parse_power()
            left = BinaryExpr(op=op, left=left, right=right,
                              line=op_tok.line, col=op_tok.col)
        return left

    def _parse_power(self) -> Any:
        """Parse exponentiation (**) — right-associative, higher than * / MOD."""
        left = self._parse_unary()
        if self._at(TokenType.POWER):
            op_tok = self._advance()
            right = self._parse_power()  # right-associative
            return BinaryExpr(op="**", left=left, right=right,
                              line=op_tok.line, col=op_tok.col)
        return left

    def _parse_unary(self) -> Any:
        if self._at(TokenType.NOT):
            tok = self._advance()
            operand = self._parse_unary()
            return UnaryExpr(op="NOT", operand=operand,
                             line=tok.line, col=tok.col)
        if self._at(TokenType.MINUS):
            # Distinguish negative number from subtraction
            tok = self._advance()
            operand = self._parse_primary()
            return UnaryExpr(op="-", operand=operand,
                             line=tok.line, col=tok.col)
        return self._parse_primary()

    def _parse_primary(self) -> Any:
        tok = self._current()

        # Parenthesized expression
        if tok.type == TokenType.LPAREN:
            self._advance()
            expr = self._parse_expression()
            self._expect(TokenType.RPAREN)
            return self._parse_postfix(expr)

        # Literals
        if tok.type == TokenType.INTEGER:
            self._advance()
            return Literal(value=int(tok.value), type_hint="int",
                           line=tok.line, col=tok.col)

        if tok.type == TokenType.REAL:
            self._advance()
            return Literal(value=float(tok.value), type_hint="real",
                           line=tok.line, col=tok.col)

        if tok.type == TokenType.HEX_LIT:
            self._advance()
            return Literal(value=self._parse_hex_value(tok.value), type_hint="hex",
                           line=tok.line, col=tok.col)

        if tok.type == TokenType.TIME_LIT:
            self._advance()
            from .plc_types import parse_time_literal
            return Literal(value=parse_time_literal(tok.value), type_hint="time",
                           line=tok.line, col=tok.col)

        if tok.type == TokenType.STRING_LIT:
            self._advance()
            return Literal(value=tok.value, type_hint="string",
                           line=tok.line, col=tok.col)

        if tok.type == TokenType.TRUE:
            self._advance()
            return Literal(value=True, type_hint="bool",
                           line=tok.line, col=tok.col)

        if tok.type == TokenType.FALSE:
            self._advance()
            return Literal(value=False, type_hint="bool",
                           line=tok.line, col=tok.col)

        # Hash variable: #Name
        if tok.type == TokenType.HASH:
            self._advance()
            name = tok.value  # Hash token value is the name after #
            ref = VarRef(name=name, has_hash=True,
                         line=tok.line, col=tok.col)
            return self._parse_postfix(ref)

        # Quoted identifier: "BlockName"
        if tok.type == TokenType.QUOTED_IDENT:
            self._advance()
            ref = QualifiedRef(name=tok.value,
                               line=tok.line, col=tok.col)
            return self._parse_postfix(ref)

        # Address: %I0.0, %QW10
        if tok.type == TokenType.ADDRESS:
            self._advance()
            return VarRef(name=tok.value, has_hash=False,
                          line=tok.line, col=tok.col)

        # Identifier (could be variable, function call, or type conversion)
        if tok.type == TokenType.IDENT:
            self._advance()
            name = tok.value

            # Check for function call: Name(...)
            if self._at(TokenType.LPAREN):
                self._advance()
                # Check if this is a named-param call (FB call) or positional (function call)
                if self._at(TokenType.RPAREN):
                    self._advance()
                    return self._parse_postfix(FunctionCall(name=name, args=[],
                                                            line=tok.line, col=tok.col))

                # Peek ahead to see if it's named (name :=) or positional
                if self._at(TokenType.IDENT) and self._peek(1).type in (TokenType.ASSIGN, TokenType.ARROW):
                    # Named params - this is an FB/FC call
                    params = self._parse_call_params()
                    self._expect(TokenType.RPAREN)
                    return self._parse_postfix(FBCallStmt(
                        instance=VarRef(name=name, line=tok.line, col=tok.col),
                        params=params, line=tok.line, col=tok.col))

                # Positional args (e.g. INT_TO_REAL(#x))
                args = [self._parse_expression()]
                while self._match(TokenType.COMMA):
                    args.append(self._parse_expression())
                self._expect(TokenType.RPAREN)
                return self._parse_postfix(FunctionCall(name=name, args=args,
                                                        line=tok.line, col=tok.col))

            ref = VarRef(name=name, has_hash=False,
                         line=tok.line, col=tok.col)
            return self._parse_postfix(ref)

        # Skip unknown and return a dummy
        self._advance()
        return Literal(value=0, type_hint="int",
                       line=tok.line, col=tok.col)

    def _parse_postfix(self, expr: Any) -> Any:
        """Parse postfix operators: .member, [index], (params)."""
        while True:
            if self._at(TokenType.DOT):
                dot_tok = self._advance()
                if self._at(TokenType.IDENT):
                    member = self._advance().value
                    expr = MemberAccess(object=expr, member=member,
                                        line=dot_tok.line, col=dot_tok.col)
                elif self._at(TokenType.HASH):
                    member = self._advance().value
                    expr = MemberAccess(object=expr, member=member,
                                        line=dot_tok.line, col=dot_tok.col)
                else:
                    break
            elif self._at(TokenType.LBRACKET):
                br_tok = self._advance()
                indices = [self._parse_expression()]
                while self._match(TokenType.COMMA):
                    indices.append(self._parse_expression())
                self._expect(TokenType.RBRACKET)
                index = indices[0] if len(indices) == 1 else indices
                expr = ArrayAccess(array=expr, index=index,
                                   line=br_tok.line, col=br_tok.col)
            elif (self._at(TokenType.LPAREN) and
                  isinstance(expr, (QualifiedRef, VarRef, MemberAccess))):
                lp_tok = self._advance()  # consume (
                if self._at(TokenType.RPAREN):
                    self._advance()
                    expr = FBCallStmt(instance=expr, params=[],
                                      line=lp_tok.line, col=lp_tok.col)
                elif (self._at(TokenType.IDENT) and
                      self._peek(1).type in (TokenType.ASSIGN, TokenType.ARROW)):
                    params = self._parse_call_params()
                    self._expect(TokenType.RPAREN)
                    expr = FBCallStmt(instance=expr, params=params,
                                      line=lp_tok.line, col=lp_tok.col)
                else:
                    # Positional args
                    args = [self._parse_expression()]
                    while self._match(TokenType.COMMA):
                        args.append(self._parse_expression())
                    self._expect(TokenType.RPAREN)
                    name = expr.name if hasattr(expr, 'name') else str(expr)
                    expr = FunctionCall(name=name, args=args,
                                        line=lp_tok.line, col=lp_tok.col)
            else:
                break
        return expr

    # ── Helpers ──────────────────────────────────────────────────────────────

    @staticmethod
    def _parse_hex_value(s: str) -> int:
        """Parse hex literal like 16#FF00."""
        if '#' in s:
            _, hex_part = s.split('#', 1)
            return int(hex_part.replace('_', ''), 16)
        return int(s, 16)


# ─── Public API ──────────────────────────────────────────────────────────────

def parse_scl(source: str) -> Program:
    """Parse SCL source code into an AST Program."""
    lexer = Lexer(source)
    tokens = lexer.tokenize()
    parser = Parser(tokens)
    return parser.parse()
