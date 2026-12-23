import ast
import builtins
import inspect
import math
import os
import struct
import textwrap

try:
    from . import _native
except ImportError:
    _native = None
if os.environ.get('TTYENGINE_PURE'):
    _native = None

_KINDS = {'int': 'i', 'float': 'f', 'bool': 'b'}
_LIMIT = 1 << 53
_MAXREG = 60000
_OPS = {}
if _native is not None:
    _OPS = {name: n for n, name in enumerate(_native.nfn_ops())}
_REASON = '_native_reason'


class NativeError(ValueError):
    pass


class _Reject(Exception):
    pass


class _Label:
    __slots__ = ('at',)

    def __init__(self):
        self.at = None


def _bits(kind, value):
    if kind == 'f':
        return struct.unpack('<Q', struct.pack('<d', value))[0]
    return int(value) & 0xFFFFFFFFFFFFFFFF


_CALLS = {
    math.sqrt: 'sqrt',
    math.floor: 'floor',
    math.ceil: 'ceil',
    math.fabs: 'fabs',
}
_BUILTIN_CALLS = ('abs', 'min', 'max', 'int', 'float', 'round')
_MATH_CONSTS = {'pi': math.pi, 'e': math.e, 'tau': math.tau, 'inf': math.inf}
_COMPARE = {
    ast.Lt: ('LT', False), ast.LtE: ('LE', False), ast.Gt: ('LT', True), ast.GtE: ('LE', True),
    ast.Eq: ('EQ', False), ast.NotEq: ('NE', False),
}
_ARITH = {
    ast.Add: ('FADD', 'IADD'), ast.Sub: ('FSUB', 'ISUB'), ast.Mult: ('FMUL', 'IMUL'),
    ast.FloorDiv: ('FFLOORDIV', 'IFLOORDIV'), ast.Mod: ('FMOD', 'IMOD'),
}
_BITS = {
    ast.BitAnd: 'IAND', ast.BitOr: 'IOR', ast.BitXor: 'IXOR', ast.LShift: 'ISHL', ast.RShift: 'ISHR',
}


class _Compiler:
    def __init__(self, fn, tree):
        self.fn = fn
        self.tree = tree
        self.line0 = fn.__code__.co_firstlineno - 1
        self.code = []
        self.consts = {}
        self.constval = {}
        self.nlocal = 0
        self.ntemp = 0
        self.tdepth = 0
        self.vars = {}
        self.defined = set()
        self.loops = []
        self.guards = []
        self.guarded = set()
        self.rets = ''
        self.params = []

    def reject(self, node, message):
        line = getattr(node, 'lineno', None)
        if line is not None:
            message = 'line %d: %s' % (self.line0 + line, message)
        raise _Reject(message)

    def emit(self, op, a=None, b=None, c=None):
        self.code.append([op, a, b, c])

    def const(self, kind, value):
        bits = _bits(kind, value)
        key = (kind, bits)
        reg = self.consts.get(key)
        if reg is None:
            reg = ('c', len(self.consts))
            self.consts[key] = reg
            self.constval[reg] = (kind, value)
        return reg

    def local(self, count=1):
        reg = ('l', self.nlocal)
        self.nlocal += count
        return reg

    def temp(self, count=1):
        reg = ('t', self.tdepth)
        self.tdepth += count
        if self.tdepth > self.ntemp:
            self.ntemp = self.tdepth
        return reg

    def guard(self, name, value):
        if name in self.guarded:
            return
        self.guarded.add(name)
        self.guards.append((self.fn.__globals__, name, value))

    def lookup(self, node, name):
        env = self.fn.__globals__
        if name in env:
            value = env[name]
            self.guard(name, value)
            return value, True
        if hasattr(builtins, name):
            return getattr(builtins, name), False
        self.reject(node, "name '%s' is not defined" % name)

    def build(self):
        node = self.tree
        args = node.args
        if args.vararg or args.kwarg or args.kwonlyargs or args.defaults or args.kw_defaults:
            self.reject(node, 'only plain positional parameters without defaults are supported')
        if self.fn.__code__.co_freevars:
            self.reject(node, 'uses variables of an enclosing function')
        for arg in list(getattr(args, 'posonlyargs', [])) + list(args.args):
            kind = self.annotation(arg.annotation, arg, "parameter '%s'" % arg.arg)
            if len(kind) != 1:
                self.reject(arg, "parameter '%s' must be int, float or bool" % arg.arg)
            reg = self.local()
            self.vars[arg.arg] = (reg, kind)
            self.defined.add(arg.arg)
            self.params.append((reg, kind))
        if node.returns is None:
            self.reject(node, 'the return type must be annotated')
        self.rets = self.annotation(node.returns, node, 'the return value')
        if self.block(node.body) is not True:
            self.reject(node, 'every path must end in a return')

    def annotation(self, ann, node, what):
        if ann is None:
            self.reject(node, '%s needs a type annotation (int, float or bool)' % what)
        if isinstance(ann, ast.Name) and ann.id in _KINDS:
            return _KINDS[ann.id]
        if isinstance(ann, ast.Tuple) and len(ann.elts) > 1 and all(isinstance(e, ast.Name) and e.id in _KINDS for e in ann.elts):
            return ''.join(_KINDS[e.id] for e in ann.elts)
        if isinstance(ann, ast.Subscript):
            base = ann.value
            name = base.id if isinstance(base, ast.Name) else getattr(base, 'attr', None)
            if name in ('Tuple', 'tuple'):
                inner = ann.slice
                if hasattr(ast, 'Index') and isinstance(inner, ast.Index):
                    inner = inner.value
                items = inner.elts if isinstance(inner, ast.Tuple) else [inner]
                kinds = ''
                for item in items:
                    if not (isinstance(item, ast.Name) and item.id in _KINDS):
                        self.reject(node, '%s must be a tuple of int, float or bool' % what)
                    kinds += _KINDS[item.id]
                if len(kinds) > 1:
                    return kinds
        self.reject(node, '%s must be annotated int, float or bool' % what)

    def block(self, body):
        for stmt in body:
            self.tdepth = 0
            if self.stmt(stmt):
                return True
        return False

    def stmt(self, node):
        method = getattr(self, 's_' + type(node).__name__, None)
        if method is None:
            self.reject(node, 'unsupported statement %s' % type(node).__name__)
        return method(node)

    def s_Pass(self, node):
        return False

    def s_Expr(self, node):
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return False
        self.reject(node, 'an expression statement has no effect here')

    def s_Return(self, node):
        value = node.value
        if value is None:
            self.reject(node, 'return needs a value')
        if len(self.rets) == 1:
            reg, kind = self.expr(value)
            if kind != self.rets:
                self.reject(node, 'returns %s but the function is annotated %s' % (_name(kind), _name(self.rets)))
            self.emit('RET', reg, 1)
            return True
        if not isinstance(value, ast.Tuple) or len(value.elts) != len(self.rets):
            self.reject(node, 'return a tuple of %d values' % len(self.rets))
        regs = []
        for elt, want in zip(value.elts, self.rets):
            reg, kind = self.expr(elt)
            if kind != want:
                self.reject(elt, 'returns %s where %s is declared' % (_name(kind), _name(want)))
            hold = self.temp()
            self.emit('MOV', hold, reg)
            regs.append(hold)
        base = self.temp(len(regs))
        for n, reg in enumerate(regs):
            self.emit('MOV', ('t', base[1] + n), reg)
        self.emit('RET', base, len(regs))
        return True

    def target(self, node, name, kind):
        var = self.vars.get(name)
        if var is None:
            return self.local()
        if var[1] != kind:
            self.reject(node, "'%s' holds %s here and %s elsewhere; give it one type (write 0.0 for a float)" % (name, _name(kind), _name(var[1])))
        return var[0]

    def store(self, node, name, value):
        reg, kind = value
        var = self.vars.get(name)
        if var is None:
            self.vars[name] = (reg, kind)
        elif var[1] != kind:
            self.reject(node, "'%s' holds %s here and %s elsewhere; give it one type (write 0.0 for a float)" % (name, _name(kind), _name(var[1])))
        self.defined.add(name)

    def assign_name(self, node, name, expr):
        var = self.vars.get(name)
        dest = var[0] if var is not None else self.local()
        reg, kind = self.expr(expr, dest)
        if var is not None and var[1] != kind:
            self.reject(node, "'%s' holds %s here and %s elsewhere; give it one type (write 0.0 for a float)" % (name, _name(kind), _name(var[1])))
        if reg != dest:
            self.emit('MOV', dest, reg)
        self.vars[name] = (dest, kind)
        self.defined.add(name)

    def s_Assign(self, node):
        targets = node.targets
        if len(targets) == 1 and isinstance(targets[0], ast.Tuple):
            names = targets[0].elts
            if not isinstance(node.value, ast.Tuple) or len(node.value.elts) != len(names):
                self.reject(node, 'unpack a tuple of the same length')
            held = []
            for elt in node.value.elts:
                reg, kind = self.expr(elt)
                hold = self.temp()
                self.emit('MOV', hold, reg)
                held.append((hold, kind))
            for name, value in zip(names, held):
                if not isinstance(name, ast.Name):
                    self.reject(node, 'only plain names can be assigned')
                self.bind(node, name.id, value)
            return False
        for target in targets:
            if not isinstance(target, ast.Name):
                self.reject(node, 'only plain names can be assigned')
        first = targets[0].id
        self.assign_name(node, first, node.value)
        for target in targets[1:]:
            self.bind(node, target.id, self.vars[first])
        return False

    def bind(self, node, name, value):
        reg, kind = value
        var = self.vars.get(name)
        if var is None:
            dest = self.local()
        else:
            if var[1] != kind:
                self.reject(node, "'%s' holds %s here and %s elsewhere; give it one type (write 0.0 for a float)" % (name, _name(kind), _name(var[1])))
            dest = var[0]
        if dest != reg:
            self.emit('MOV', dest, reg)
        self.vars[name] = (dest, kind)
        self.defined.add(name)

    def s_AnnAssign(self, node):
        if not isinstance(node.target, ast.Name) or node.value is None:
            self.reject(node, 'only plain annotated assignments are supported')
        kind = self.annotation(node.annotation, node, "'%s'" % node.target.id)
        if len(kind) != 1:
            self.reject(node, 'annotate int, float or bool')
        var = self.vars.get(node.target.id)
        if var is not None and var[1] != kind:
            self.reject(node, "'%s' holds %s here and %s elsewhere" % (node.target.id, _name(var[1]), _name(kind)))
        self.assign_name(node, node.target.id, node.value)
        if self.vars[node.target.id][1] != kind:
            self.reject(node, "'%s' is annotated %s but the value is %s" % (node.target.id, _name(kind), _name(self.vars[node.target.id][1])))
        return False

    def s_AugAssign(self, node):
        if not isinstance(node.target, ast.Name):
            self.reject(node, 'only plain names can be assigned')
        name = node.target.id
        var = self.vars.get(name)
        if var is None or name not in self.defined:
            self.reject(node, "'%s' is used before it is assigned" % name)
        fake = ast.BinOp(left=ast.Name(id=name, ctx=ast.Load()), op=node.op, right=node.value)
        ast.copy_location(fake, node)
        ast.copy_location(fake.left, node)
        reg, kind = self.expr(fake, var[0])
        if kind != var[1]:
            self.reject(node, "'%s' is %s but the result is %s; use %s" % (name, _name(var[1]), _name(kind), 'a float literal such as 0.0 for the variable' if kind == 'f' else 'int(...)'))
        if reg != var[0]:
            self.emit('MOV', var[0], reg)
        return False

    def s_If(self, node):
        test = self.cond(node.test)
        other = _Label()
        end = _Label()
        before = set(self.defined)
        self.emit('JF', None, test, other)
        done1 = self.block(node.body)
        after1 = set(self.defined)
        if not done1:
            self.emit('JMP', None, None, end)
        other.at = len(self.code)
        self.defined = set(before)
        done2 = self.block(node.orelse) if node.orelse else False
        after2 = set(self.defined)
        end.at = len(self.code)
        if done1 and done2:
            self.defined = before
            return True
        if done1:
            self.defined = after2
        elif done2:
            self.defined = after1
        else:
            self.defined = after1 & after2
        return False

    def s_While(self, node):
        if node.orelse:
            self.reject(node, 'while ... else is not supported')
        top = _Label()
        end = _Label()
        top.at = len(self.code)
        self.tdepth = 0
        test = self.cond(node.test)
        self.emit('JF', None, test, end)
        before = set(self.defined)
        self.loops.append((end, top))
        self.block(node.body)
        self.loops.pop()
        self.emit('JMP', None, None, top)
        end.at = len(self.code)
        self.defined = before
        return False

    def s_For(self, node):
        if node.orelse:
            self.reject(node, 'for ... else is not supported')
        call = node.iter
        if not (isinstance(node.target, ast.Name) and isinstance(call, ast.Call) and isinstance(call.func, ast.Name)):
            self.reject(node, 'only "for name in range(...)" loops are supported')
        value, _ = self.lookup(call, call.func.id)
        if value is not range or call.keywords or not 1 <= len(call.args) <= 3:
            self.reject(node, 'only "for name in range(...)" loops are supported')
        regs = []
        for arg in call.args:
            reg, kind = self.expr(arg)
            if kind != 'i':
                self.reject(arg, 'range() arguments must be int, found %s' % _name(kind))
            hold = self.temp()
            self.emit('MOV', hold, reg)
            regs.append(hold)
        if len(regs) == 1:
            start, stop, step = self.const('i', 0), regs[0], self.const('i', 1)
        elif len(regs) == 2:
            start, stop, step = regs[0], regs[1], self.const('i', 1)
        else:
            start, stop, step = regs
        name = node.target.id
        var = self.vars.get(name)
        if var is not None and var[1] != 'i':
            self.reject(node, "'%s' is %s elsewhere but a loop counter is int" % (name, _name(var[1])))
        counter = var[0] if var is not None else self.local()
        base = self.local(3)
        self.emit('MOV', ('l', base[1] + 1), step)
        self.emit('FORINIT', base, start, stop)
        top = _Label()
        end = _Label()
        top.at = len(self.code)
        self.emit('FORNEXT', base, counter, end)
        before = set(self.defined)
        self.vars[name] = (counter, 'i')
        self.defined.add(name)
        self.loops.append((end, top))
        self.block(node.body)
        self.loops.pop()
        self.emit('JMP', None, None, top)
        end.at = len(self.code)
        self.defined = before
        return False

    def s_Break(self, node):
        if not self.loops:
            self.reject(node, "'break' outside a loop")
        self.emit('JMP', None, None, self.loops[-1][0])
        return True

    def s_Continue(self, node):
        if not self.loops:
            self.reject(node, "'continue' outside a loop")
        self.emit('JMP', None, None, self.loops[-1][1])
        return True

    def expr(self, node, dest=None):
        method = getattr(self, 'e_' + type(node).__name__, None)
        if method is None:
            self.reject(node, 'unsupported expression %s' % type(node).__name__)
        return method(node, dest)

    def out(self, dest):
        return dest if dest is not None else self.temp()

    def e_Constant(self, node, dest):
        value = node.value
        if isinstance(value, bool):
            return self.const('b', value), 'b'
        if isinstance(value, int):
            if not -(1 << 63) <= value < (1 << 63):
                self.reject(node, 'integer literal does not fit 64 bits')
            return self.const('i', value), 'i'
        if isinstance(value, float):
            return self.const('f', value), 'f'
        self.reject(node, 'only numbers and booleans are supported')

    def e_Name(self, node, dest):
        name = node.id
        var = self.vars.get(name)
        if var is not None:
            if name not in self.defined:
                self.reject(node, "'%s' may be used before it is assigned" % name)
            return var
        value, glob = self.lookup(node, name)
        kind = type(value)
        if glob and kind in (int, float, bool):
            return self.const(_short(kind), value), _short(kind)
        self.reject(node, "'%s' is not a number or a local variable" % name)

    def e_Attribute(self, node, dest):
        if isinstance(node.value, ast.Name):
            value, glob = self.lookup(node, node.value.id)
            if value is math and node.attr in _MATH_CONSTS:
                return self.const('f', _MATH_CONSTS[node.attr]), 'f'
        self.reject(node, 'unsupported attribute access')

    def to_float(self, reg, kind):
        if kind == 'f':
            return reg
        if kind == 'b':
            raise _Reject('booleans cannot be used as numbers here')
        const = self.constval.get(reg)
        if const is not None:
            return self.const('f', float(const[1]))
        hold = self.temp()
        self.emit('ITOF', hold, reg)
        return hold

    def to_exact(self, reg, kind):
        if kind == 'f':
            return reg
        const = self.constval.get(reg)
        if const is not None and abs(const[1]) <= _LIMIT:
            return self.const('f', float(const[1]))
        hold = self.temp()
        self.emit('ITOFX', hold, reg)
        return hold

    def e_UnaryOp(self, node, dest):
        op = node.op
        if isinstance(op, ast.Not):
            return self.cond(node), 'b'
        if isinstance(op, ast.USub) and isinstance(node.operand, ast.Constant) and type(node.operand.value) in (int, float):
            value = -node.operand.value
            if type(value) is int:
                if not -(1 << 63) <= value < (1 << 63):
                    self.reject(node, 'integer literal does not fit 64 bits')
                return self.const('i', value), 'i'
            return self.const('f', value), 'f'
        reg, kind = self.expr(node.operand)
        if kind == 'b':
            self.reject(node, 'booleans cannot be used as numbers')
        if isinstance(op, ast.UAdd):
            return reg, kind
        out = self.out(dest)
        if isinstance(op, ast.USub):
            self.emit('INEG' if kind == 'i' else 'FNEG', out, reg)
            return out, kind
        if isinstance(op, ast.Invert) and kind == 'i':
            self.emit('INOT', out, reg)
            return out, kind
        self.reject(node, 'unsupported unary operator')

    def e_BinOp(self, node, dest):
        op = type(node.op)
        lreg, lkind = self.expr(node.left)
        rreg, rkind = self.expr(node.right)
        if lkind == 'b' or rkind == 'b':
            self.reject(node, 'booleans cannot be used as numbers')
        if op in _BITS:
            if lkind != 'i' or rkind != 'i':
                self.reject(node, 'bit operations need int operands')
            out = self.out(dest)
            self.emit(_BITS[op], out, lreg, rreg)
            return out, 'i'
        if op is ast.Div:
            if lkind == 'i' and rkind == 'i':
                out = self.out(dest)
                self.emit('IDIVF', out, lreg, rreg)
                return out, 'f'
            lreg = self.to_float(lreg, lkind)
            rreg = self.to_float(rreg, rkind)
            out = self.out(dest)
            self.emit('FDIV', out, lreg, rreg)
            return out, 'f'
        if op in _ARITH:
            fop, iop = _ARITH[op]
            if lkind == 'i' and rkind == 'i':
                out = self.out(dest)
                self.emit(iop, out, lreg, rreg)
                return out, 'i'
            lreg = self.to_float(lreg, lkind)
            rreg = self.to_float(rreg, rkind)
            out = self.out(dest)
            self.emit(fop, out, lreg, rreg)
            return out, 'f'
        if op is ast.Pow:
            self.reject(node, "'**' is not supported; use multiplication or math.sqrt")
        self.reject(node, 'unsupported operator')

    def truth(self, reg, kind):
        if kind == 'b':
            return reg
        out = self.temp()
        if kind == 'i':
            self.emit('INE', out, reg, self.const('i', 0))
        else:
            self.emit('FNE', out, reg, self.const('f', 0.0))
        return out

    def cond(self, node):
        if isinstance(node, ast.BoolOp):
            return self.boolop(node, True)[0]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            out = self.temp()
            self.emit('NOT', out, self.cond(node.operand))
            return out
        return self.truth(*self.expr(node))

    def boolop(self, node, as_cond):
        out = self.temp()
        end = _Label()
        last = len(node.values) - 1
        for n, value in enumerate(node.values):
            if as_cond:
                reg = self.cond(value)
            else:
                reg, kind = self.expr(value)
                if kind != 'b':
                    self.reject(value, 'and/or on numbers returns one of the numbers; compare it first (x != 0)')
            self.emit('MOV', out, reg)
            if n != last:
                self.emit('JF' if isinstance(node.op, ast.And) else 'JT', None, out, end)
        end.at = len(self.code)
        return out, 'b'

    def e_BoolOp(self, node, dest):
        return self.boolop(node, False)

    def e_IfExp(self, node, dest):
        out = self.temp()
        test = self.cond(node.test)
        other = _Label()
        end = _Label()
        self.emit('JF', None, test, other)
        reg1, kind1 = self.expr(node.body)
        self.emit('MOV', out, reg1)
        self.emit('JMP', None, None, end)
        other.at = len(self.code)
        reg2, kind2 = self.expr(node.orelse)
        if kind1 != kind2:
            self.reject(node, 'both branches must have the same type (%s vs %s)' % (_name(kind1), _name(kind2)))
        self.emit('MOV', out, reg2)
        end.at = len(self.code)
        return out, kind1

    def e_Compare(self, node, dest):
        out = self.temp()
        end = _Label()
        left = self.expr(node.left)
        last = len(node.ops) - 1
        for n, (op, comp) in enumerate(zip(node.ops, node.comparators)):
            right = self.expr(comp)
            reg = self.compare(node, type(op), left, right)
            self.emit('MOV', out, reg)
            if n != last:
                self.emit('JF', None, out, end)
            left = right
        end.at = len(self.code)
        return out, 'b'

    def compare(self, node, op, left, right):
        if op not in _COMPARE:
            self.reject(node, 'unsupported comparison')
        name, swap = _COMPARE[op]
        (lreg, lkind), (rreg, rkind) = left, right
        if swap:
            lreg, rreg = rreg, lreg
            lkind, rkind = rkind, lkind
        out = self.temp()
        if lkind == 'b' or rkind == 'b':
            if lkind != rkind or name not in ('EQ', 'NE'):
                self.reject(node, 'booleans can only be compared with == and != to booleans')
            self.emit('B' + name, out, lreg, rreg)
            return out
        if lkind == rkind == 'i':
            self.emit('I' + name, out, lreg, rreg)
            return out
        if lkind != rkind:
            lreg = self.to_exact(lreg, lkind)
            rreg = self.to_exact(rreg, rkind)
        self.emit('F' + name, out, lreg, rreg)
        return out

    def e_Call(self, node, dest):
        if node.keywords or not isinstance(node.func, (ast.Name, ast.Attribute)):
            self.reject(node, 'unsupported call')
        func = node.func
        if isinstance(func, ast.Name):
            value, glob = self.lookup(node, func.id)
            if glob:
                name = _CALLS.get(value)
            else:
                name = func.id if func.id in _BUILTIN_CALLS else None
        else:
            name = None
            if isinstance(func.value, ast.Name):
                value, glob = self.lookup(node, func.value.id)
                if value is math:
                    name = _CALLS.get(getattr(math, func.attr, None))
        if name is None:
            self.reject(node, 'only abs, min, max, int, float, round and math.sqrt/floor/ceil/fabs can be called')
        args = [self.expr(arg) for arg in node.args]
        if any(kind == 'b' for _, kind in args):
            self.reject(node, 'booleans cannot be used as numbers')
        out = self.out(dest)
        count = len(args)
        if name in ('min', 'max'):
            if count < 2:
                self.reject(node, '%s needs at least two arguments' % name)
            kind = args[0][1]
            if any(k != kind for _, k in args):
                self.reject(node, '%s needs arguments of one type; convert with float(...)' % name)
            acc = args[0][0]
            op = ('F' if kind == 'f' else 'I') + name.upper()
            for n, (reg, _) in enumerate(args[1:], 2):
                step = out if n == count else self.temp()
                self.emit(op, step, acc, reg)
                acc = step
            if acc is not out:
                self.emit('MOV', out, acc)
            return out, kind
        if count != 1:
            self.reject(node, '%s takes one argument here' % name)
        reg, kind = args[0]
        if name == 'abs':
            self.emit('IABS' if kind == 'i' else 'FABS', out, reg)
            return out, kind
        if name == 'int':
            if kind == 'i':
                return reg, 'i'
            self.emit('FTRUNC', out, reg)
            return out, 'i'
        if name == 'float':
            return self.to_float(reg, kind), 'f'
        if name in ('round', 'floor', 'ceil'):
            if kind != 'f':
                self.reject(node, '%s needs a float argument' % name)
            self.emit({'round': 'FROUND', 'floor': 'FFLOOR', 'ceil': 'FCEIL'}[name], out, reg)
            return out, 'i'
        reg = self.to_float(reg, kind)
        self.emit('FSQRT' if name == 'sqrt' else 'FABS', out, reg)
        return out, 'f'

    def assemble(self):
        nconst = len(self.consts)
        nlocal = self.nlocal
        total = nconst + nlocal + self.ntemp
        if total > _MAXREG or len(self.code) > _MAXREG:
            raise _Reject('function is too large')

        def index(reg):
            if reg is None:
                return 0
            if isinstance(reg, int):
                return reg
            if isinstance(reg, _Label):
                return reg.at
            kind, n = reg
            if kind == 'c':
                return n
            if kind == 'l':
                return nconst + n
            return nconst + nlocal + n

        code = []
        for op, a, b, c in self.code:
            code.append((_OPS[op], index(a), index(b), index(c)))
        init = [0] * max(total, 1)
        for (kind, bits), reg in self.consts.items():
            init[reg[1]] = bits
        params = [(index(reg), kind) for reg, kind in self.params]
        guards = [(env, name, value) for env, name, value in self.guards]
        return code, init, params, self.rets, guards


def _short(kind):
    return {int: 'i', float: 'f', bool: 'b'}[kind]


def _name(kind):
    return {'i': 'int', 'f': 'float', 'b': 'bool'}.get(kind, kind)


def _parse(fn):
    try:
        source = textwrap.dedent(inspect.getsource(fn))
    except (OSError, TypeError):
        raise _Reject('the source code is not available')
    try:
        module = ast.parse(source)
    except SyntaxError:
        raise _Reject('the source code could not be parsed')
    for node in module.body:
        if isinstance(node, ast.FunctionDef) and node.name == fn.__name__:
            return node
    raise _Reject('only plain functions can be compiled')


class _ModuleName(str):
    def __get__(self, obj, owner=None):
        return self if obj is None else obj.__wrapped__.__module__


def _restore_module(cls):
    name = cls.__dict__.get('__module__')
    if type(name) is str:
        cls.__module__ = _ModuleName(name)


def compile(fn, pure=False, stateless=False):
    if _native is None:
        raise _Reject('the native core is not available (pure mode)')
    if not inspect.isfunction(fn):
        raise _Reject('only plain functions can be compiled')
    tree = _parse(fn)
    builder = _Compiler(fn, tree)
    builder.build()
    code, init, params, rets, guards = builder.assemble()
    names = [(reg, kind) for reg, kind in params]
    built = _native.nfn_build(
        code, init, names, rets, guards, fn, fn.__name__, fn.__qualname__, fn.__module__, fn.__doc__,
        pure, stateless,
    )
    _restore_module(type(built))
    return built


def _mark(fn, pure, stateless):
    if stateless or pure:
        try:
            fn._pure = True
            if stateless:
                fn._stateless = True
        except Exception:
            pass
    return fn


def _make(fn, strict, pure=False, stateless=False):
    try:
        return compile(fn, pure, stateless)
    except _Reject as error:
        reason = str(error)
    except Exception as error:
        reason = '%s: %s' % (type(error).__name__, error)
    if strict:
        raise NativeError('%s cannot be compiled: %s' % (getattr(fn, '__qualname__', fn), reason))
    try:
        setattr(fn, _REASON, reason)
    except Exception:
        pass
    return _mark(fn, pure, stateless)


def native(fn=None, *, strict=False, pure=False, stateless=False):
    if fn is None:
        return lambda target: _make(target, strict, pure, stateless)
    return _make(fn, strict, pure, stateless)


def reason(fn):
    if getattr(fn, 'compiled', False):
        return None
    return getattr(fn, _REASON, 'not decorated with @native')
