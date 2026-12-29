import re
import bc_log
from bc_labels import LABEL_DEF, DEF_DIRECTIVE, LABEL_REF, strip_asm_comment, asm_labels
from bc_stdlib import runtime_banner, runtime_head, runtime_fragments, runtime_tail
import bc_ir
# the short variable access table and helpers live with the templates (bc_ir.py, #131); re-exported here
from bc_ir import SHORT_VAR_ENTRIES, offset8, short_var_entry_name, short_var_entry, short_var_text
from array import array
from dataclasses import dataclass

class CompilerError(Exception):
    pass

class UndeclaredVariableError(CompilerError):
    '''A variable is in no scope. The error is recorded through Context.add_error before this is raised.'''
    pass

STACKHEAD = "sys_stackhead"
HEAPHEAD = "sys_heaphead"
END_SYMBOL = "__end"    # defined by blink: the address after the last placed byte
HEAP_SYMBOL = "__heap"  # defined by blink from the #heap address (only when a module has #heap)
MAX_SYMBOL_NAME = 255   # BOF v1 name limit (bof.MAX_CONTENT)
_QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")
_DEF_VALUE = re.compile(r'^\s*\.def\s+([A-Za-z_][A-Za-z0-9_]*)\s*,\s*(\S+)')

def object_refs(text):
    '''(defined, referenced) labels of generated assembly, quoted literals excluded (a string
    such as "a:b" is not a reference).'''
    return asm_labels('\n'.join(_QUOTED.sub("''", strip_asm_comment(line)) for line in text.splitlines()))

def _runtime_defs():
    '''The `.def NAME, VALUE` constants of the runtime (e.g. os_metacall): local in RUNTIME.O, so an
    object module that references one gets its own copy of the line.'''
    defs = {}
    for fragment in runtime_fragments:
        for line in fragment.text.splitlines():
            match = _DEF_VALUE.match(strip_asm_comment(line))
            if match is not None:
                defs.setdefault(match.group(1), match.group(2))
    return defs

def object_entry_text(main_label, cpu = bc_ir.CPU_BC8183):
    '''Object mode (C13, D4/D5): the text of the entry stub and the program cells at the head of F_main's
    section (shared by Context.object_entry and the .IR expander, #131). On the bc8186 (ABI v2, #301) the stub
    also sets xsxi to the new stack head; it pushes nothing.'''
    heap, heap_text = 'mov csci, :{0}'.format(HEAP_SYMBOL), HEAP_SYMBOL
    xsxi = '\n                mov xsxi, csci' if cpu == bc_ir.CPU_BC8186 else ''
    return """;MAIN ENTRYPOINT (falls through from runtime_entry)
;&STACKHEAD <- {0}
                mov csci, :{0}{6}
                mov dsdi, :{1}
                cal :poke16
;&HEAPHEAD <- {3}
                {4}
                mov dsdi, :{2}
                cal :poke16
                cal :{5}
                ret
{1}: .db 0x00, 0x00
{2}: .db 0x00, 0x00
""".format(END_SYMBOL, STACKHEAD, HEAPHEAD, heap_text, heap, main_label, xsxi)

# the flat main entry on the bc8186 (ABI v2, #301): xsxi <- the new stack head, right after it is computed
FLAT_ENTRY_XSXI = '\n                mov xsxi, csci'

def object_section(label, head, code, data):
    '''Object mode: one function's section: the entry head (main only), its code, then its strings.'''
    return '.sect {0}\n{1}{2}{3}\n'.format(label, head, code, data)

def object_declarations(text, addr_directives, link_names, globals_, prototype_externs):
    '''Object mode (C13, A14): the declarations before the sections `text`: #code/#heap/#codelimit and #link
    lines, .global for `globals_`, .extern for the prototypes without a body (declaration order) and then for
    every other label the code references (sorted), .def copies of referenced runtime constants.'''
    defined, referenced = object_refs(text)
    externs = list(prototype_externs)
    runtime_defs = _runtime_defs()
    defs = []
    for label in sorted(referenced - defined):
        if label in runtime_defs:
            defs.append('.def {0}, {1}\n'.format(label, runtime_defs[label]))
        elif label not in externs:
            externs.append(label)
    decls = ['#{0} 0x{1:04x}\n'.format(kind, value) for kind, value in addr_directives]
    decls += ['#link {0}\n'.format(name) for name in link_names]
    decls += ['.global {0}\n'.format(label) for label in dict.fromkeys(globals_)]
    decls += ['.extern {0}\n'.format(label) for label in externs]
    return ''.join(decls) + ''.join(defs)

def short_var_access(context, routine, offset):
    '''The code of an access with |offset| < 127: the entry call when the offset is in the set, else the 5-byte form.'''
    return short_var_text(routine, offset)

def hi(b):
    return (b >> 8) & 0xff

def lo(b):
    return b & 0xff

class Scope:
    def __init__(self, context, prev_scope = None, startoffset = None):
        self.variables = {}
        self.funcparams = {}
        self.context = context
        self.offset = 0
        if startoffset is None:
            startoffset = 0 if prev_scope is None else prev_scope.startoffset + prev_scope.offset
        self.startoffset = startoffset
        self.prev_scope = prev_scope
        self.declaredOnly = False
        self.depth = 0 if prev_scope is None else prev_scope.depth + 1
        # G16 v2 (#211): a function's own scope is its frame of `framesize` bytes; sys_stackhead
        # points at the frame's end while the body runs, so its variables sit at offset - framesize
        self.framesize = None
        # #212: a `{ }` block inside a function: a compile-time scope whose locals take the next
        # free slots of the enclosing frame (offsets go on from the enclosing scope's); it moves nothing
        self.block = False
        # frame scope only: the highest offset any of its own or its blocks' locals reached; the
        # body was laid out as frame_size() computed when it ends at 0
        self.high = 0
        # bytes of `offset` not stored yet: the call argument being evaluated (a call nested in it
        # may overwrite that slot, so it is not part of the shift k, D3)
        self.pending = 0

    def is_frame(self):
        return self.framesize is not None

    def in_frame(self):
        '''A function's frame scope or one of its block scopes: the frame ends at its startoffset.'''
        return self.is_frame() or self.block

    def frame_scope(self):
        '''The scope of the function being emitted (None outside a function).'''
        scope = self
        while scope is not None and not scope.is_frame():
            scope = scope.prev_scope
        return scope

    def add_variable(self, vartype, varname, funcparam = False, calltrace = '', position = None):
        # #212 (D6): a redeclaration in this block is an error below, not a shadowing warning
        if self.block and self.funcparams.get(varname) is None and self.variables.get(varname) is None:
            self.warn_if_shadowing(varname, position)
        if funcparam:
            if self.funcparams.get(varname) is not None:
                self.context.add_error(
                    'Function parameter {0} was already defined in this scope {1}'.format(varname, calltrace), position)

            # a local declaration also arrives here (VARIABLE_DECLARATION passes a text, not True): 'param' tells them apart
            self.funcparams[varname] = {
                'name': varname,
                'type': vartype,
                'offset': self.offset,
                'startoffset': self.startoffset,
                'param': funcparam is True,
                'position': position
            }
        else:
            if self.variables.get(varname) is not None:
                self.context.add_error(
                    'Variable {0} was already defined in this scope'.format(varname), position)

            self.variables[varname] = {
                'name': varname,
                'type': vartype,
                'offset': self.offset,
                'startoffset': self.startoffset,
                'position': position
            }

        self.offset += self.length(vartype, position)
        if self.in_frame():
            frame = self.frame_scope()
            frame.high = max(frame.high, self.offset)

    def warn_if_shadowing(self, varname, position = None):
        '''#212 (D6): a block's declaration hides an outer local or parameter of the same function; warn only.'''
        scope = self.prev_scope
        while scope is not None:
            found = scope.funcparams.get(varname)
            if found is not None and found['param']:
                self.context.add_warning('variable {0} shadows parameter {0}'.format(varname), position)
                return
            if found is not None or scope.variables.get(varname) is not None:
                self.context.add_warning('variable {0} shadows an outer variable'.format(varname), position)
                return
            if scope.is_frame():
                return
            scope = scope.prev_scope

    def length(self, vartype, position = None):
        if vartype == 'word': return 2
        elif vartype == 'byte': return 1
        
        self.context.add_error('Unknown type {0}'.format(vartype), position)

    def _find_variable(self, varname):
        """Look the name up through this scope and the previous ones. Returns None when it is in no scope."""
        if not self.declaredOnly:
            res = self.funcparams.get(varname)
            if res is not None:
                return res

        res = self.variables.get(varname)
        if res is None and self.prev_scope is not None:
            res = self.prev_scope._find_variable(varname)
            if res is not None:
                scopeoffset = self.startoffset - self.prev_scope.startoffset
                res = {
                    'name' : res['name'],
                    'type' : res['type'],
                    'offset': res['offset'] - scopeoffset,
                    'startoffset': self.startoffset,
                    'position': res['position']
                }
        return res

    def get_variable(self, varname, position = None):
        res = self._find_variable(varname)
        if res is None:
            self.context.add_error("Undeclared variable {0}".format(varname), position)
            raise UndeclaredVariableError("Undeclared variable {0}".format(varname))
        return res

    def get_variable_declared_only(self):
        self.declaredOnly = True

    def get_variable_all(self):
        self.declaredOnly = False

    def offset_sum(self):
        sum=0
        curr_scope=self
        while(curr_scope is not None):
            sum+=curr_scope.offset
            curr_scope = curr_scope.prev_scope
        return sum

class Context:
    def __init__(self, codeaddr = 0x0000, heapaddr = 0x3000, hardkill = True, codelimit = None, obj = False, asm_extensions = False,
                 cpu = bc_ir.CPU_BC8183, *, source_map = None, source_comments = False):
        # source_map: text position of a node -> original location (lookup(position)); None: errors have no location
        self.source_map = source_map
        self.source_comments = source_comments
        self.last_source_comment = None
        # cpu: the target CPU (bc.py always passes bc_ir.TARGET_CPU, the bc8186, #301; the API default bc8183 is the
        # frozen reference set, D-6). On the bc8186 the variable accesses use the frame templates
        # (bc_ir.BC8186_TEMPLATES) and the entry stubs set xsxi. The recorded ops are the same for both CPUs
        self.cpu = cpu
        # obj: object mode (`bc --obj`, C13): F_name labels, one section per function, no link step,
        # no runtime paste; see object_basm()
        self.obj = obj
        # asm_extensions: accept the text form asm "..." (`bc --asm-extensions`, host only); an error otherwise
        self.asm_extensions = asm_extensions
        self.main_functions = None  # obj: names of the functions defined in the main source file (None: all)
        self.addr_directives = []   # obj: [(kind 'code'/'heap'/'codelimit', address)] in source order
        self.link_names = []        # obj: #link names, first-seen order
        self.module_labels = {}     # flat: F_name exported by a #link'ed .basm module -> module path (C14)
        self.module_fragments = []  # flat: [(module path, Fragment)] of the loaded modules, link then file order
        self._module_b_refs = None  # cache of module_b_references()
        self.data = ''
        self.basm = ''
        self.errors = []
        self.code_segment_addr = codeaddr
        self.heap_segment_addr = heapaddr
        self.code_limit_addr = codelimit
        self.scope = Scope(self)
        self.nextident = 0
        self.function_dict = { }
        self.hardkill = hardkill
        self.hint_loaddsdi = False
        self.chunks = []
        # the op layer (#131, bc_ir.py): every piece of code text is one op, recorded per function
        self.strict_ops = False  # True: code text outside an op (Context.emit) raises CompilerError
        self.ir_functions = []   # [{'name', 'label', 'global', 'ops': [(op, payload)]}] in emission order
        self.ir_loose = []       # ops emitted outside a function (an expression emitted alone, e.g. by a test)
        self.ir_labels = {}      # local label text -> IR number (0, 1, 2... in allocation order)
        self.ir_directives = []  # LINK / ADDR ops of the source, in source order (set by bc.py --ir)
        self.text_asm = []       # asm "..." texts (host-only, no IR form)
        self._ir_function = None
        self._previous_op = None
        self._previous_span = None  # range of its template in basm, for a two-op constant store

    def emit(self, code):
        '''Appends text that is not an op: comments (and, unless strict_ops, anything a caller writes directly).'''
        if self.strict_ops and bc_ir.is_code_text(code):
            raise CompilerError('code text outside an op: {0!r}'.format(code))
        self.basm += code

    def emit_host(self, code):
        '''Appends host-only text that has no IR form (asm "...", the data segment, the runtime paste).'''
        self.basm += code

    def op(self, name, *payload, ref = None, indent = None):
        '''Emits one IR op (#131): records (name, payload) in the current function and appends its
        template text. ref is the text name the op refers to (label, called function, string label);
        indent is host layout only (the same instructions are indented differently at some sites).'''
        if name == 'FUNC':
            self._ir_function = {'name': payload[0], 'label': ref, 'global': bool(payload[1] & 1), 'ops': []}
            self.ir_functions.append(self._ir_function)
        ops = self._ir_function['ops'] if self._ir_function is not None else self.ir_loose
        text = bc_ir.constant_store(self._previous_op, name, payload, self.cpu)
        if text is not None:
            # Keep intervening comments, but never combine across host-only assembly.
            start, end = self._previous_span
            between = self.basm[end:]
            if bc_ir.is_code_text(between):
                text = None
            else:
                self.basm = self.basm[:start] + between
        if text is None:
            text = bc_ir.render(name, payload, ref, indent, self.cpu)
        self._previous_op = (name, payload)
        self._previous_span = (len(self.basm), len(self.basm) + len(text))
        ops.append(self._previous_op)
        if name == 'ENDF':
            self._ir_function = None
        self.basm += text

    def ir_label(self, label):
        '''The IR number of a local label (a new one for a label not seen before).'''
        return self.ir_labels.setdefault(label, len(self.ir_labels))

    def is_global_function(self, name):
        '''Object mode: a function's label is .global (main, and the functions of the main source file).'''
        return name == 'main' or self.main_functions is None or name in self.main_functions

    def prepend(self, code):
        self.basm = code + self.basm

    def emit_data(self, data):
        label = self.get_next_data_label()
        self.data += bc_ir.string_text(label, data)
        return label
    
    def load_a(self, i8):
        return """mov a, 0x{0:02x}""".format(i8)

    def load_csci(self, i16):
        return """mov cs, 0x{0:02x}
                mov ci, 0x{1:02x}""".format(hi(i16), lo(i16))

    def load_dsdi(self, i16):
        return """mov ds, 0x{0:02x}
                mov di, 0x{1:02x}""".format(hi(i16), lo(i16))

    def source_location(self, position):
        '''The original location of a text position (Instruction.position); None without a position or a map.'''
        if position is None or self.source_map is None:
            return None
        return self.source_map.lookup(position)

    def emit_source_comment(self, position):
        if not self.source_comments:
            return
        location = self.source_location(position)
        if location is None:
            return
        comment = '\n; {0}:{1}'.format(location.file, location.line)
        if comment != self.last_source_comment:
            self.emit(comment)
            self.last_source_comment = comment

    def emit_statement(self, statement):
        if not isinstance(statement, (VARIABLE_DECLARATION, STATEMENT_COMMENT, CODE_BLOCK)):
            self.emit_source_comment(statement.position)
        statement.emit(self)

    def add_error(self, message, position = None):
        '''Reports an error and records its bare message. position: the `position` of the node to blame;
        None for an error about the whole file.'''
        bc_log.error(message, location = self.source_location(position))
        self.errors.append(message)

    def add_warning(self, message, position = None):
        '''Reports a warning, located like an error; it does not stop the compile.'''
        bc_log.warning(message, location = self.source_location(position))

    def add_variable(self, vartype, varname, funcparam = False, calltrace = '', position = None):
        self.scope.add_variable(vartype, varname, funcparam, calltrace, position)

    def get_variable(self, varname, position = None):
        return self.scope.get_variable(varname, position)

    def get_variable_declared_only(self):
        self.scope.get_variable_declared_only()

    def get_variable_all(self):
        self.scope.get_variable_all()

    def get_next_label(self):
        self.nextident += 1
        label = "LABEL{0:04x}".format(self.nextident)
        self.ir_label(label)
        return label

    def get_next_data_label(self):
        self.nextident += 1
        return "DATA{0:04x}".format(self.nextident)

    def add_preamble(self):
        self.prepend(""";
                .org 0x{0:04x}
""".format(self.code_segment_addr))

    def push_scope(self, caller, framesize = None):
        '''Opens a scope. With framesize, it is a function's frame (G16 v2, #211): the prologue
        STACKHEAD += framesize is emitted and its variables get offsets from -framesize up to 0.
        A scope opened inside a frame or block scope (a call's arguments) starts at the frame's end,
        so it moves nothing; one opened inside another call's arguments moves past the bytes already
        stored there (D3).'''
        prev = self.scope
        if framesize is None and prev.in_frame():
            startoffset = prev.startoffset
        else:
            startoffset = prev.startoffset + prev.offset - prev.pending
        self.scope = Scope(self, prev, startoffset)
        scopeoffset = startoffset - prev.startoffset
        if scopeoffset < 0:
            raise CompilerError('Scope push error')
        self.emit_stackhead_up(scopeoffset, self.scope.depth)
        if framesize is not None:
            self.scope.framesize = framesize
            self.scope.offset = -framesize
            self.scope.high = -framesize
            self.emit_stackhead_up(framesize, self.scope.depth)
        bc_log.trace("PUSH SCOPE (startoffset={0}, depth={1}, caller={2})".format(self.scope.startoffset, self.scope.depth, caller))

    def push_block(self):
        '''Opens a block scope (#212): its locals take the next free slots of the enclosing frame,
        after every slot live in the enclosing scopes; nothing is emitted.'''
        prev = self.scope
        if not prev.in_frame():
            raise CompilerError('Block outside a function')
        self.scope = Scope(self, prev, prev.startoffset)
        self.scope.block = True
        self.scope.offset = prev.offset
        self.scope.depth = prev.depth
        bc_log.trace("PUSH BLOCK (offset={0}, depth={1})".format(self.scope.offset, self.scope.depth))

    def pop_block(self):
        '''Closes a block scope: its names go out of scope and its slots are free again; nothing is emitted.'''
        if not self.scope.block:
            raise CompilerError('Block pop error')
        self.scope = self.scope.prev_scope
        bc_log.trace("POP BLOCK (offset={0}, depth={1})".format(self.scope.offset, self.scope.depth))

    def emit_stackhead_up(self, scopeoffset, depth):
        '''Emit STACKHEAD += scopeoffset (nothing for 0). csci is preserved.'''
        if scopeoffset > 0:
            self.emit("""
    ;depth {1}: STACKHEAD += {0}""".format(scopeoffset, depth))
            self.op('ENTER', scopeoffset)

    def pop_scope(self, caller):
        oldscope = self.scope
        self.scope = self.scope.prev_scope
        if self.scope is None:
            raise CompilerError('Scope none error')
        scopeoffset = oldscope.startoffset - self.scope.startoffset
        bc_log.trace("POP SCOPE (startoffset={0}, offset={1}, diff={2}, depth={3}, caller={4})".format(self.scope.startoffset, self.scope.offset, scopeoffset, self.scope.depth, caller))
        if scopeoffset < 0:
            raise CompilerError('Scope pop error')
        self.emit_stackhead_down(scopeoffset, self.scope.depth)

    def emit_stackhead_down(self, scopeoffset, depth):
        '''Emit STACKHEAD -= scopeoffset (nothing for 0). csci is preserved, so a return value survives.'''
        if scopeoffset > 0:
            self.emit("""
    ;depth {1}: STACKHEAD -= {0}""".format(scopeoffset, depth))
            self.op('LEAVE', scopeoffset)

    def get_function_call_label(self, function_name, position = None):
        if self.obj:
            label = 'F_{0}'.format(function_name)  # G16: full name, case kept, no number
            if len(label) > MAX_SYMBOL_NAME:
                self.add_error('Function {0}: the symbol {1} is longer than {2} characters'.format(
                    function_name, 'F_' + function_name[:10] + '...', MAX_SYMBOL_NAME), position)
            return label
        if 'F_' + function_name in self.module_labels:
            return 'F_' + function_name  # flat (C14): the routine of a #link'ed .basm module
        if 'F_' + function_name in self.module_b_references():
            self.nextident += 1  # the numbering of the other labels stays as without this rule
            return 'F_' + function_name  # flat (C17): a B function that a #link'ed module calls
        if len(function_name) > 10:
            function_name = function_name[:10]
        function_name = function_name.upper()
        self.nextident += 1

        return "F{0}{1:04x}".format(function_name, self.nextident)

    def module_b_references(self):
        '''Flat (C17): the F_ labels that the loaded module fragments reference and no module defines,
        i.e. the B functions the modules call. Those functions are labelled F_name.'''
        key = len(self.module_fragments)
        if self._module_b_refs is None or self._module_b_refs[0] != key:
            defined = set()
            referenced = set()
            for _, fragment in self.module_fragments:
                fragment_defined, fragment_referenced = asm_labels(fragment.text)
                defined |= fragment_defined
                referenced |= fragment_referenced
            self._module_b_refs = (key, {label for label in referenced - defined if label.startswith('F_')})
        return self._module_b_refs[1]

    def get_function_data(self, function_name):
        return self.function_dict.get(function_name)

    def set_function_data(self, function_name, data):
        self.function_dict[function_name] = data

    def begin_chunk(self, name):
        '''Starts the chunk of one function: its code and the strings created while emitting it.'''
        self.chunks.append({'name': name, 'code': [len(self.basm), None], 'data': [len(self.data), None]})

    def end_chunk(self):
        chunk = self.chunks[-1]
        chunk['code'][1] = len(self.basm)
        chunk['data'][1] = len(self.data)
        if self.source_comments and not self.obj:
            # Each flat chunk needs its own first comment until we know which functions survive.
            chunk['last_source_comment'] = self.last_source_comment
            self.last_source_comment = None

    def link_functions(self, entry):
        '''Keeps only the function chunks reachable from the entry code by :label references.

        Every function was already emitted (label numbering and errors as without this step); a chunk
        is kept when kept text references a label it defines (its F... label, jump labels, strings or
        labels in its asm strings). Text outside the chunks is kept. Kept chunks stay in source order.'''
        if len(self.chunks) == 0:
            return
        code_parts = []  # (chunk index or None for text outside chunks, text)
        pos = 0
        for index, chunk in enumerate(self.chunks):
            start, end = chunk['code']
            code_parts.append((None, self.basm[pos:start]))
            code_parts.append((index, self.basm[start:end]))
            pos = end
        code_parts.append((None, self.basm[pos:]))

        owner = {}
        chunk_refs = []
        for index, chunk in enumerate(self.chunks):
            text = self.basm[chunk['code'][0]:chunk['code'][1]] + '\n' + self.data[chunk['data'][0]:chunk['data'][1]]
            defined, referenced = asm_labels(text)
            for label in defined:
                owner.setdefault(label, index)
            chunk_refs.append(referenced)

        pending = set(asm_labels(entry)[1])
        for index, text in code_parts:
            if index is None:
                pending |= asm_labels(text)[1]
        kept = set()
        module_kept = set()
        while True:
            while pending:
                label = pending.pop()
                index = owner.get(label)
                if index is None or index in kept:
                    continue
                kept.add(index)
                pending |= chunk_refs[index]
            if not self.module_fragments:
                break
            # C17: a kept module fragment may call a B function (F_name): keep that function too
            text = entry + ''.join(text for index, text in code_parts if index is None or index in kept)
            text += ''.join(self.data[self.chunks[index]['data'][0]:self.chunks[index]['data'][1]] for index in kept)
            stdlib = self.stdlib_closure(text)
            for path, fragment in self.module_fragments:
                if (path, fragment.name) in stdlib and (path, fragment.name) not in module_kept:
                    module_kept.add((path, fragment.name))
                    pending |= asm_labels(fragment.text)[1]
            if not pending:
                break

        if self.source_comments:
            # Two functions can share a source line. Suppress duplicates only between kept chunks.
            previous = None
            for i, (index, text) in enumerate(code_parts):
                if index in kept:
                    if previous and text.startswith(previous + '\n'):
                        code_parts[i] = (index, text[len(previous):])
                    previous = self.chunks[index]['last_source_comment']
        self.basm = ''.join(text for index, text in code_parts if index is None or index in kept)
        data = []
        pos = 0
        for index, chunk in enumerate(self.chunks):
            start, end = chunk['data']
            data.append(self.data[pos:start])
            if index in kept:
                data.append(self.data[start:end])
            pos = end
        data.append(self.data[pos:])
        self.data = ''.join(data)
        for index, chunk in enumerate(self.chunks):
            if index not in kept:
                bc_log.trace('Dropped unused function {0}'.format(chunk['name']))

    def add_data_segment(self):
        if len(self.data) > 0:
            self.emit("""
;>>>>>>>>>>DATA SEGMENT<<<<<<<<<<<<<""")
            self.emit_host(self.data)

    def stdlib_closure(self, text):
        '''Keys ('runtime', name) / (module path, name) of the runtime and module fragments that the
        text references, plus the closure of their dependencies.'''
        # one closure over the runtime fragments and the fragments of the #link'ed modules (C14);
        # keys: ('runtime', name) and (module path, name)
        owner = {}
        deps = {}
        for fragment in runtime_fragments:
            key = ('runtime', fragment.name)
            deps[key] = [('runtime', dep) for dep in fragment.deps]
            for label in asm_labels(fragment.text)[0]:
                owner.setdefault(label, key)
        for path, fragment in self.module_fragments:
            for label in asm_labels(fragment.text)[0]:
                owner.setdefault(label, (path, fragment.name))
        for path, fragment in self.module_fragments:
            key = (path, fragment.name)
            deps[key] = [owner[label] for label in sorted(asm_labels(fragment.text)[1])
                         if label in owner and owner[label] != key]
        pending = [owner[label] for label in asm_labels(text)[1] if label in owner]
        kept = set()
        while pending:
            key = pending.pop()
            if key not in kept:
                kept.add(key)
                pending.extend(deps[key])
        return kept

    def add_stdlib(self):
        '''Appends the runtime: only the fragments referenced by the kept output plus the closure of
        their declared dependencies, in template order; then the heap/stack head data and sys_codeend.'''
        kept = self.stdlib_closure(self.basm)
        self.emit_host(runtime_banner)
        self.emit_host(runtime_head)
        for fragment in runtime_fragments:
            if ('runtime', fragment.name) in kept:
                self.emit_host(fragment.text)
            else:
                bc_log.trace('Dropped unused runtime routine {0}'.format(fragment.name))
        for path, fragment in self.module_fragments:
            if (path, fragment.name) in kept:
                self.emit_host(fragment.text)
            else:
                bc_log.trace('Dropped unused module routine {0} ({1})'.format(fragment.name, path))
        self.emit_host(runtime_tail.format(STACKHEAD, HEAPHEAD, hi(self.heap_segment_addr), lo(self.heap_segment_addr)))
        # End-of-image label on the first assert line (costs no bytes), then the optional #codelimit assert
        self.emit_host('sys_codeend: .assert :sys_codeend < 0x{0:04x}\n'.format(self.heap_segment_addr))
        if self.code_limit_addr is not None:
            self.emit_host('.assert :sys_codeend < 0x{0:04x}\n'.format(self.code_limit_addr))

    def object_entry(self, main_label):
        '''Object mode (C13, D4/D5): the entry stub and the program cells at the head of F_main's
        section. RUNTIME's entry falls through into it (blink places F_main's section right after
        the entry); the cells come after the stub's ret, so they are never executed. A module with main needs
        #heap (A3): without it the default heap would lie inside bdos, so it is an error and no object is written.'''
        if not any(kind == 'heap' for kind, _ in self.addr_directives):
            self.add_error('object mode: a module with main needs #heap (the default heap would lie inside bdos)')
        return object_entry_text(main_label, self.cpu)

    def object_basm(self):
        '''Object mode (C13): the whole object-mode .basm (without the generated header) after every
        function was emitted. Declarations first (A14): #code/#heap/#codelimit and #link lines,
        .global for the functions of the main source file (functions of #included .b files keep
        local labels, D3a) and for the program cells, .extern for prototypes without a body and for
        every other label the code references, .def copies of referenced runtime constants. Then one
        `.sect F_name` per function in source order: its code, then its strings.'''
        sections = []
        globals_ = []
        for chunk in self.chunks:
            name = chunk['name']
            label = self.function_dict[name]['label']
            code = self.basm[chunk['code'][0]:chunk['code'][1]].lstrip('\n')
            data = self.data[chunk['data'][0]:chunk['data'][1]]
            head = ''
            if name == 'main':
                head = self.object_entry(label)
                globals_ += [label, STACKHEAD, HEAPHEAD]
            elif self.main_functions is None or name in self.main_functions:
                globals_.append(label)
            sections.append(object_section(label, head, code, data))
        text = ''.join(sections)
        externs = [data['label'] for data in self.function_dict.values() if not data['code']]
        return object_declarations(text, self.addr_directives, self.link_names, globals_, externs) + text

class Instruction:
    # Offset of the node's first character in the preprocessed text, set by the grammar. A plain attribute,
    # not a dataclass field: it is no constructor argument and not part of equality or the text of a node.
    # None for a node built by hand or by the compiler.
    position = None

    def __str__(self):
        return "instruction"

    def emit(self, context):
        pass

@dataclass
class EXPRESSION_CONSTANT(Instruction):
    i16: int

    def __str__(self):
        return "CONST(0x{0:04x})".format(self.i16)

    def emit(self, context):
        context.op('LDCD' if context.hint_loaddsdi else 'LDC', self.i16 & 0xffff)

# a string literal is at most 254 bytes in both compilers (D17, #108)
MAX_STRING_LITERAL = 254


@dataclass
class EXPRESSION_CONST_STR(Instruction):
    value: str

    def __str__(self):
        return 'CONST("{0}")'.format(self.value)

    def emit(self, context):
        if len(self.value.encode('latin-1', 'replace')) > MAX_STRING_LITERAL:
            context.add_error('string longer than {0} bytes'.format(MAX_STRING_LITERAL), self.position)
        label = context.emit_data(self.value)
        context.op('LDSD' if context.hint_loaddsdi else 'LDS', self.value.encode('latin-1', 'replace'), ref = label)
        
@dataclass
class EXPRESSION_TERM(Instruction):
    term : object

    def __str__(self):
        return "TERM({})".format(self.term)

    def emit(self, context: Context):
        bc_log.trace('TERM {0}'.format(self.term))
        if isinstance(self.term, str):
            var = context.get_variable(self.term, self.position)
            bc_log.trace('TERM {0} IS VAR {1}'.format(self.term, var))
            # the template picks the entry / short / long form from the offset (C21)
            context.op('LDVB' if var['type'] == 'byte' else 'LDVW', var['offset'])
            return
        
        self.term.emit(context)        

@dataclass
class EXPRESSION_UNARY(Instruction):
    operator: str
    operand: object

    def __str__(self):
        return "{0} {1}".format(self.operand, self.operator)

    def emit(self, context):
        if self.operator == '#':
            if isTermWithConst(self.operand):
                emit_dsdi_const(context, self.operand)
                context.op('PEEK')
            else:
                self.operand.emit(context)
                context.op('DEREF')
        elif self.operator == '!':
            emit_truth(context, self.operand)
            context.op('NOT')
        elif self.operator == '~':
            self.operand.emit(context)
            context.op('INV')
        else:
            context.add_error(
                "Unknown unary operator '{0}'".format(self.operator), self.position)


oper2lib = {
    '+': 'add',
    '-': 'sub',
    '*': 'mul',
    '/': 'div',
    '%': 'mod',
    '=': None,
    '>=': None,
    '!=': None,
    '<=': None,
    '>': None,
    '<': None,
    '&&': None,
    '||': None,
    '&' : None,
    '|' : None,
    '<<': None,
    '>>': None
}

opercommutative = {
    '+': True,
    '-': False,
    '*': True,
    '/': False,
    '%': False,
    '=': True,
    '>=': False,
    '!=': True,
    '<=': False,
    '>': False,
    '<': False,
    '&&': True,
    '||': True,
    '&' : True,
    '|' : True,
    '<<': False,
    '>>': False
}

def isTermWithConst(obj):
    if hasattr(obj, 'operand1'):
        return len(obj.arguments)==0 and isTermWithConst(obj.operand1)
    elif hasattr(obj, 'term'):
        return isTermWithConst(obj.term)
    elif hasattr(obj, 'i16'):
        return True
    elif hasattr(obj, 'value') and obj.__str__().startswith('CONST("'):
        return True
    return False

def isTermWithConstNumber(obj, value):
    if hasattr(obj, 'operand1'):
        return len(obj.arguments)==0 and isTermWithConstNumber(obj.operand1, value)
    elif hasattr(obj, 'term'):
        return isTermWithConstNumber(obj.term, value)
    elif hasattr(obj, 'i16'):
        return obj.i16 == value
    return False

def emit_dsdi_const(context, expr):
    # constant or string operand: load straight into ds:di (no cs:ci round trip)
    context.hint_loaddsdi = True
    try:
        expr.emit(context)
    finally:
        context.hint_loaddsdi = False

@dataclass
class EXPRESSION_BINARY(Instruction):
    operand1: object
    arguments: array

    def __str__(self):
        if len(self.arguments) == 0:
            return self.operand1.__str__()

        ret = '{0}'.format(self.operand1)
        for elem in self.arguments:
            ret += ' {1} {0}'.format(elem[0], elem[1])
        return ret

    def emit(self, context, condition = False, truth = False):
        '''Value code: the result in csci. With condition (#213, C22), a trailing && leaves its
        result only in A and the flags (Z = false) and skips the word conversion. A || chain gives
        0/1 (B 1.5, #18), normalised once after its last ||; with condition or truth (the value is
        only tested for non-zero: an operand of &&, || or !) it keeps the raw or csci, dsdi.'''
        first = self.arguments[0] if self.arguments else None
        if first is not None and first[0] in ('=', '!=') and isTermWithConst(self.operand1) \
                and not isTermWithConst(first[1]):
            # constant left operand of = / != (#213, D2): swapped, same value, no psh/pop
            first[1].emit(context)
            emit_dsdi_const(context, self.operand1)
            self.logic(context, first[0], first[1])
            arguments = self.arguments[1:]
        else:
            self.emit_operand(context, self.operand1, first)
            arguments = self.arguments
        for index, elem in enumerate(arguments):
            if elem[0] not in oper2lib or elem[0] not in opercommutative:
                raise CompilerError("Unknown binary operator '{0}'".format(elem[0]))
            self.emit_right_operand(context, elem)
            if condition and elem[0] == '&&' and index == len(arguments) - 1:
                self.emit_and(context)
                continue
            lib = oper2lib[elem[0]]
            if not lib:
                if not self.logic(context, elem[0], elem[1]):
                    raise CompilerError("Unknown binary operator '{0}'".format(elem[0]))
                continue
            if lib in ('div', 'mod') and not (isTermWithConst(elem[1]) and not isTermWithConstNumber(elem[1], 0)):
                # a divisor that may be 0 (#136, C23): checked routine, fatal 0xfd on a zero divisor
                context.op('DIVC' if lib == 'div' else 'MODC')
                continue
            context.op(bc_ir.binary_op(elem[0]))
        if arguments and arguments[-1][0] == '||' and not (condition or truth):
            self.emit_or_value(context)

    @staticmethod
    def emit_operand(context, expr, elem):
        '''An operand of the operator in elem: one of && / || only needs its truth value.'''
        if elem is not None and elem[0] in ('&&', '||'):
            emit_truth(context, expr)
        else:
            expr.emit(context)

    @staticmethod
    def emit_or_value(context):
        '''The value of a || chain: csci = 1 when csci is non-zero, else 0.'''
        context.op('ORV')

    def emit_right_operand(self, context, elem):
        '''Loads the right operand elem[1] into dsdi; the left one stays in csci (for a commutative
        operator with a non-constant right operand it ends in dsdi and the right one in csci).'''
        if opercommutative[elem[0]]:
            if(isTermWithConst(elem[1])):
                emit_dsdi_const(context, elem[1])
            else:
                context.op('PUSH', indent = 20)
                self.emit_operand(context, elem[1], elem)
                context.op('POPD', indent = 20)
        elif isTermWithConst(elem[1]):
            emit_dsdi_const(context, elem[1])
        else:
            context.op('PUSH')
            elem[1].emit(context)
            context.op('SWAP')

    @staticmethod
    def emit_and(context):
        '''&& of csci and dsdi into A: 1 or 0, Z set when 0 (false).'''
        context.op('ANDF')

    def logic(self, context, oper, arg):
        '''The value-context operator oper (no library routine): one BIN op, or the zero forms of
        >= / != / > (the right operand is the constant 0). False for an unknown operator.'''
        if oper == '>=' and isTermWithConstNumber(arg, 0):
            context.op('GEZ')
        elif oper == '!=' and isTermWithConstNumber(arg, 0):
            context.op('NEZ')
        elif oper == '>' and isTermWithConstNumber(arg, 0):
            context.op('GTZ')
        elif oper in ('=', '>=', '!=', '<', '>', '<=', '&&', '||', '&', '|', '<<', '>>'):
            context.op(bc_ir.binary_op(oper))
        else:
            return False
        return True

# Conditions (#213, C22): if/while branch on the CPU flags. emit_condition emits an expression
# "as a condition" up to, but not including, its jump to the false label, and returns the jump
# test: 'z', 'nz', 'c' or 'nc' (jrx <test> to the false label), None (always true: no jump) or
# 'always' (always false: unconditional jump). The caller allocates the label and emits the jump.

CONDITION_MIRROR = {'=': '=', '!=': '!=', '<': '>', '>': '<', '<=': '>=', '>=': '<='}

NEGATED_TEST = {'z': 'nz', 'nz': 'z', 'c': 'nc', 'nc': 'c', None: 'always', 'always': None}

# operator -> (L and R swapped in the sub, jump test to the false label); L - R borrows (C) iff L < R
COMPARE_TEST = {
    '=': (False, 'nz'),
    '!=': (False, 'z'),
    '<': (False, 'nc'),
    '>=': (False, 'c'),
    '>': (True, 'nc'),
    '<=': (True, 'c'),
}

def unwrap_condition(expr):
    '''Drops parentheses and the single-operand levels of the precedence chain.'''
    while True:
        if isinstance(expr, EXPRESSION_BINARY) and len(expr.arguments) == 0:
            expr = expr.operand1
        elif isinstance(expr, EXPRESSION_TERM) and isinstance(expr.term, (EXPRESSION_BINARY, EXPRESSION_UNARY)):
            expr = expr.term
        else:
            return expr

def emit_truth(context, expr):
    '''Emits expr where only its truth (non-zero) counts: a || chain keeps its raw or csci, dsdi.'''
    inner = unwrap_condition(expr)
    if isinstance(inner, EXPRESSION_BINARY) and inner.arguments and inner.arguments[-1][0] == '||':
        inner.emit(context, truth = True)
    else:
        expr.emit(context)

def const_number(expr):
    '''The 16-bit value of a numeric constant (a char too), else None.'''
    expr = unwrap_condition(expr)
    if isinstance(expr, EXPRESSION_TERM) and isinstance(expr.term, EXPRESSION_CONSTANT):
        expr = expr.term
    if isinstance(expr, EXPRESSION_CONSTANT):
        return expr.i16 & 0xffff
    return None

def emit_condition(context, expr, negate = False):
    '''Emits expr as a condition (see above) and returns the jump test to the false label.'''
    expr = unwrap_condition(expr)
    if isinstance(expr, EXPRESSION_UNARY) and expr.operator == '!':
        return emit_condition(context, expr.operand, not negate)
    if isinstance(expr, EXPRESSION_BINARY) and len(expr.arguments) == 1 \
            and expr.arguments[0][0] in COMPARE_TEST:
        test = emit_compare_condition(context, expr.operand1, expr.arguments[0][0], expr.arguments[0][1])
    elif isinstance(expr, EXPRESSION_BINARY) and expr.arguments and expr.arguments[-1][0] in ('&&', '||'):
        # B semantics: both operands evaluated, no short-circuit; branch on the flags of the
        # final && (and 0x01) or || (or csci, dsdi): Z = false
        expr.emit(context, condition = True)
        test = 'z'
    else:
        expr.emit(context)
        context.op('TEST')
        test = 'z'
    return NEGATED_TEST[test] if negate else test

def emit_compare_condition(context, left, oper, right):
    '''L oper R as one 16-bit sub (unsigned, as the eq16/gt16/gteq16 helpers) and a jump test.'''
    if isTermWithConst(left) and not isTermWithConst(right):
        left, right, oper = right, left, CONDITION_MIRROR[oper]
    k = const_number(right)
    left.emit(context)
    if k == 0 and oper != '<':
        if oper == '>=':
            return None
        context.op('TEST')
        return 'nz' if oper in ('=', '<=') else 'z'
    swapped, test = COMPARE_TEST[oper]
    if k is not None and (not swapped or k < 0xffff):
        if swapped:
            # L > k <=> L >= k + 1;  L <= k <=> L < k + 1
            k += 1
            test = 'c' if oper == '>' else 'nc'
        context.op('CMPK', k)
        return test
    if isTermWithConst(right):
        emit_dsdi_const(context, right)
        lpair, rpair = 'csci', 'dsdi'
    else:
        context.op('PUSH')
        right.emit(context)
        context.op('POPD')
        lpair, rpair = 'dsdi', 'csci'
    if swapped:
        lpair, rpair = rpair, lpair
    context.op('CMP' if lpair == 'csci' else 'CMPR')
    return test

def emit_condition_jump(context, test, label):
    '''The jump to the false label for a test returned by emit_condition.'''
    if test is None:
        return
    context.op(bc_ir.JUMP_OPS[test], context.ir_label(label), ref = label)

@dataclass
class VARIABLE_DECLARATION(Instruction):
    vartype: str
    varname: str

    def __str__(self):
        return '{0} {1};'.format(self.vartype, self.varname)

    def emit(self, context):
        bc_log.trace('{0} {1};'.format(self.vartype, self.varname))
        context.add_variable(self.vartype, self.varname, 'VAR DECL', position = self.position)

@dataclass
class VARIABLE_ASSIGNEMENT(Instruction):
    varname: str
    expr: object

    def __str__(self):
        return '{0}={1};'.format(self.varname, self.expr)

    def emit(self, context: Context, funcCall = False):
        bc_log.trace('{0}={1};'.format(self.varname, self.expr))
        variable_def = context.get_variable(self.varname, self.position)
        bc_log.trace('{0}'.format(variable_def))
        offset = variable_def['offset']

        if(variable_def['type'] != 'word' and variable_def['type'] != 'byte'):
            context.add_error('Unknown type {0} in assignment'.format(variable_def['type']), variable_def['position'])
        
        try:
            if funcCall: context.get_variable_declared_only()
            self.expr.emit(context)
        finally:
            if funcCall: context.get_variable_all()

        if bc_ir.is_long_offset(offset, context.cpu):
            # the long form's comment line (not an op); the template picks the form from the offset (C21)
            context.emit("""
;{0} offset {1} OPER {2}""".format(variable_def['name'], abs(offset), 'mov a, 0x01' if offset < 0 else 'xor a'))
        context.op('STVB' if variable_def['type'] == 'byte' else 'STVW', offset)



@dataclass
class CODE_BLOCK(Instruction):
    statements:list

    def __str__(self):
        return "BLOCK({0})".format(self.statements)

    def emit(self, context):
        # #212: a block is a compile-time scope in the function's frame (the function body itself is
        # emitted by FUNCTION_DECLARATION.add_code, in the frame scope); entering/leaving emits nothing
        context.push_block()
        self.emit_statements(context)
        context.pop_block()

    def emit_statements(self, context):
        for statement in self.statements:
            context.emit_statement(statement)

@dataclass
class STATEMENT_IFELSE(Instruction):
    expr:object
    code:object
    last:object

    def __str__(self):
        if self.last is None:
            return "IF({0})[{1}]".format(self.expr, self.code)
        return "IF({0})[{1}]else[{2}]".format(self.expr, self.code, self.last)

    def emit(self, context):
        test = emit_condition(context, self.expr)
        label = context.get_next_label()
        emit_condition_jump(context, test, label)
        self.code.emit(context)

        if self.last is None:
            context.op('LABEL', context.ir_label(label), ref = label)
        else:
            label2 = context.get_next_label()
            context.op('JMP', context.ir_label(label2), ref = label2)
            context.op('LABEL', context.ir_label(label), ref = label)
            context.emit_statement(self.last)
            context.op('LABEL', context.ir_label(label2), ref = label2)

@dataclass
class STATEMENT_WHILE(Instruction):
    expr:object
    code:object

    def __str__(self):
        return "WHILE({0})[{1}]".format(self.expr, self.code)

    def emit(self, context):
        label1 = context.get_next_label()
        label2 = context.get_next_label()
        context.op('LABEL', context.ir_label(label1), ref = label1)
        emit_condition_jump(context, emit_condition(context, self.expr), label2)
        self.code.emit(context)
        context.op('JMP', context.ir_label(label1), ref = label1)
        context.op('LABEL', context.ir_label(label2), ref = label2)

@dataclass
class STATEMENT_ASM(Instruction):
    expr:object

    def __str__(self):
        return "ASM[{0}]".format(self.expr)

    def emit(self, context):
        if not context.asm_extensions:
            context.add_error("asm \"{0}\" is not part of B 1.5: use the raw form 'asm item, ...;' "
                              "(numbers, :name, hi(:name), lo(:name)) or a .basm module (#link); "
                              "the text form is a host-only extension behind --asm-extensions".format(self.expr), self.position)
            return
        # host-only text, no IR form (#131)
        context.text_asm.append(self.expr)
        context.emit_host("""
                {0}""".format(self.expr))

ASM_RAW_NUMBER = re.compile(r'0|[1-9][0-9]*|0x[0-9a-fA-F]+')
ASM_RAW_LABEL = re.compile(r':[A-Za-z_][A-Za-z0-9_]*')
ASM_RAW_HILO = re.compile(r'(hi|lo)[ \t]*\([ \t]*(:[A-Za-z_][A-Za-z0-9_]*)[ \t]*\)')

@dataclass
class STATEMENT_ASM_RAW(Instruction):
    """asm item, item, ...;  one .db line; items are numbers 0-255, :name, hi(:name), lo(:name)."""
    items:list

    def __str__(self):
        return "ASM_RAW[{0}]".format(", ".join(self.items))

    def emit(self, context):
        items = []
        ok = True
        for raw in self.items:
            item = raw.strip()
            if ASM_RAW_NUMBER.fullmatch(item):
                value = int(item, 16) if item.startswith('0x') else int(item)
                if value > 255:
                    context.add_error("raw asm: {0} is out of range (0-255)".format(item), self.position)
                    ok = False
                else:
                    items.append((0, value))
            elif ASM_RAW_LABEL.fullmatch(item):
                items.append((1, item[1:]))
            elif ASM_RAW_HILO.fullmatch(item):
                m = ASM_RAW_HILO.fullmatch(item)
                items.append((2 if m.group(1) == 'hi' else 3, m.group(2)[1:]))
            else:
                context.add_error("raw asm: unknown item '{0}' (expected a number 0-255, :name, hi(:name) or lo(:name))".format(item), self.position)
                ok = False
        if ok:
            context.op('ASMB', tuple(items))

@dataclass
class STATEMENT_RETURN(Instruction):
    expr:object

    def __str__(self):
        return "RETURN({0})".format(self.expr)

    def emit(self, context):
        self.expr.emit(context)
        # The function's epilogue (G16 v2, #211): one STACKHEAD -= for its frame plus every inner
        # scope still open, after the value is in csci, which the move keeps (C8, D5).
        # Block scopes (#212) live inside the frame, so inside a block the inner part is 0.
        funcscope = context.scope.frame_scope()
        if funcscope is None:
            raise CompilerError('return outside a function')
        context.emit_stackhead_down(funcscope.framesize + context.scope.startoffset - funcscope.startoffset,
                                    funcscope.depth)
        context.op('RET')

@dataclass
class EXPRESSION_CALL(Instruction):
    function_name:str
    params:list

    def __str__(self):
        return "FUNCTION_CALL[{0}({1})]".format(self.function_name, self.params)

    def emit(self, context: Context):
        function_data = context.get_function_data(self.function_name)
        if function_data is None:
            context.add_error("Undeclared function {0}".format(self.function_name), self.position)
            return

        context.push_scope('CALL')
        bc_log.trace(function_data)
        paramdata = function_data['params']
        paramstar = function_data['paramstar']
        funcname = function_data['name']

        if paramstar:
            paramname = funcname
            if len(paramname) > 10: 
                paramname = paramname[:10]
            paramname = "{0}PLEN".format(paramname)
            context.add_variable('word', paramname, True, 'FCALL PARAMSTAR')
            varassignement = VARIABLE_ASSIGNEMENT(paramname, EXPRESSION_CONSTANT(len(self.params)))
            varassignement.emit(context, True)

        paramno = 0
        for param in self.params:
            # an argument without a declared parameter (variadic, or one too many) is its own declaration
            declared_at = param.position
            try:
                param_name = "?"
                param_data = paramdata[paramno]
                param_name = param_data['name']
                paramtype = param_data['type']
                declared_at = param_data.get('position')
            except:
                if not paramstar:
                    context.add_error('Unrecognized function {0} parameter {1}'.format(self.function_name, param_name), param.position)
                paramtype = 'word';
                param_name = 'P{0}'.format(paramno);

            context.add_variable(paramtype, param_name, True, 'FCALL PARAM', declared_at)
            # a call nested in this argument must not move past the slot it is evaluated for (D3)
            context.scope.pending = context.scope.length(paramtype)
            varassignement = VARIABLE_ASSIGNEMENT(param_name, param)
            varassignement.emit(context, True)
            context.scope.pending = 0
            paramno += 1

        context.op('CALL', function_data['name'], ref = function_data['label'])

        context.pop_scope('CALL')

@dataclass
class STATEMENT_COMMENT(Instruction):
    comment:str

    def __str__(self):
        return "COMMENT[{0}]".format(self.comment)

    def emit(self, context):
        context.emit("""
;{0}""".format(self.comment))
        
        
def frame_high_water(node, live):
    '''#212: (bytes live after node, high-water mark) when node is emitted with `live` bytes of the
    frame in use. Mirrors the emission: a declaration takes the next slot of the current scope, a
    `{ }` block gives its slots back when it closes, an if/else or while body is laid out in order.'''
    if isinstance(node, VARIABLE_DECLARATION):
        live += {'word': 2, 'byte': 1}.get(node.vartype, 0)
        return live, live
    if isinstance(node, CODE_BLOCK):
        inner, high = live, live
        for statement in node.statements:
            inner, inner_high = frame_high_water(statement, inner)
            high = max(high, inner_high)
        return live, high
    if isinstance(node, STATEMENT_IFELSE):
        live, high = frame_high_water(node.code, live)
        if node.last is not None:
            live, last_high = frame_high_water(node.last, live)
            high = max(high, last_high)
        return live, high
    if isinstance(node, STATEMENT_WHILE):
        return frame_high_water(node.code, live)
    return live, live

@dataclass
class FUNCTION_DECLARATION(Instruction):
    return_type:str
    function_name:str
    params:list
    star:str
    code:object

    def __str__(self):
        return "FUNCTION {0}({1})->{2}[{3}]".format(self.function_name, self.params, self.return_type, self.code)

    def emit(self, context):
        function_data = context.get_function_data(self.function_name)

        if function_data is None:
            function_data = self.add_declaration(context)

        if self.code is not None:
            module = context.module_labels.get('F_' + self.function_name) if not context.obj else None
            if module is not None:
                context.add_error('Function {0} has a body, but its routine F_{0} is also defined by module {1}'.format(
                    self.function_name, module), self.position)
                return
            self.add_code(function_data, context)
            function_data['code'] = True

    def add_declaration(self, context):
        params = []
        for param in self.params:
            params.append({
                'name' : param.varname,
                'type' : param.vartype,
                'position' : param.position
            })

        function_data = {
            'name': self.function_name,
            'label': context.get_function_call_label(self.function_name, self.position),
            'type': self.return_type,
            'params': params,
            'paramstar': False if self.star is None else len(self.star) > 0,
            'code': False
        }

        context.set_function_data(self.function_name, function_data)
        return function_data

    def add_func_params(self, context, function_data):
        if function_data['paramstar']:
            paramname = function_data['name']
            if len(paramname) > 10: 
                paramname = paramname[:10]
            paramname = "{0}PLEN".format(paramname)
            context.add_variable('word', paramname, True, 'FUNC DEF PARAMSTAR')

        for param in function_data['params']:
            context.add_variable(param['type'], param['name'], True, 'FUNC DEF', param.get('position'))

    def frame_size(self, function_data):
        '''G16 v2 (#211): the frame of the function, known before its body is emitted: the hidden
        variadic count word, the parameters and the deepest set of locals live at one time (#212:
        blocks are scopes in the frame, so disjoint blocks share slots; F is the high-water mark).'''
        size = {'word': 2, 'byte': 1}
        live = 2 if function_data['paramstar'] else 0
        live += sum(size.get(param['type'], 0) for param in function_data['params'])
        high = live
        for statement in self.code.statements:
            live, statement_high = frame_high_water(statement, live)
            high = max(high, statement_high)
        return high

    def add_code(self, function_data, context):
        context.begin_chunk(function_data['name'])
        context.emit_source_comment(self.position)
        context.emit("""
;FUNCTION {0}""".format(function_data['name']))
        context.op('FUNC', function_data['name'], 1 if context.is_global_function(function_data['name']) else 0,
                   ref = function_data['label'])
        framesize = self.frame_size(function_data)
        context.push_scope('FUNC', framesize)
        self.add_func_params(context, function_data)

        self.code.emit_statements(context)   # the body is the frame scope, not a block
        funcscope = context.scope
        if funcscope.high != 0 and not context.errors:
            raise CompilerError('Frame size error in function {0}: frame of {1} bytes, {2} bytes used'.format(
                function_data['name'], framesize, framesize + funcscope.high))
        statements = self.code.statements
        ends_with_return = len(statements) > 0 and isinstance(statements[-1], STATEMENT_RETURN)
        if not ends_with_return:
            context.emit_stackhead_down(framesize, funcscope.depth)
        context.pop_scope('FUNC')
        if not ends_with_return:
            context.op('RET')
        context.emit("""
;END OF FUNCTION {0}""".format(function_data['name']))
        context.op('ENDF')
        context.end_chunk()

@dataclass
class PROGRAM(Instruction):
    functions:list

    def __str__(self):
        return "PROGRAM==>{0}".format(self.functions)

    def emit(self, context):
        mainfunc = next((x for x in self.functions if x.function_name == 'main'), None)

        if mainfunc is None and not context.obj:
            context.add_error('Main entry point not found')
            return

        for function in self.functions:
            function.emit(context)

        if context.obj:
            # no entry here and no link step: the stub goes into F_main's section (object_basm)
            # and dead code is dropped by the linker (D3)
            return

        function_data = context.get_function_data(mainfunc.function_name)

        if context.hardkill:
            last_command = 'kil'
        else:
            last_command = 'ret'

        entry = (""";MAIN ENTRYPOINT
;&STACKHEAD <- STACKHEAD + 2
                mov dsdi, :{1}
                mov cs, 0x00
                mov ci, 0x02
                add csci, dsdi{6}
                mov dsdi, :{1}
                cal :poke16
;&HEAPHEAD <- {5}
                mov dsdi, :{2}
                {4}
                cal :poke16
                cal :{0}
                {3}
;FUNCTIONS""".format(function_data['label'], STACKHEAD, HEAPHEAD, last_command, context.load_csci(context.heap_segment_addr), context.heap_segment_addr,
           FLAT_ENTRY_XSXI if context.cpu == bc_ir.CPU_BC8186 else ''))
        context.link_functions(entry)
        context.prepend(entry)

        