import os
import sys
from decimal import Decimal as _Decimal, InvalidOperation as _Invalid

_active = [False]
_MODULES = (
    ('compositor', '_nat'),
    ('components.physics', '_nat_mod'),
    ('components.transform', '_nat'),
    ('components.light', '_nat'),
    ('components.inherit', '_nat'),
    ('broadphase', 'Grid'),
)


def _engage():
    if _active[0]:
        return
    _active[0] = True
    os.environ['TTYENGINE_PURE'] = '1'
    package = __name__.rpartition('.')[0]
    for name, attr in _MODULES:
        module = sys.modules.get(package + '.' + name)
        if module is not None:
            setattr(module, attr, None)
    compositor = sys.modules.get(package + '.compositor')
    if compositor is not None:
        compositor.Compositor.native = False


def _lift(value):
    kind = type(value)
    if kind is float:
        return _Decimal(repr(value))
    if kind is int or kind is bool or isinstance(value, _Decimal):
        return value
    if isinstance(value, float):
        return _Decimal(repr(float(value)))
    if isinstance(value, int):
        return int(value)
    return None


def _binary(name, reverse=False):
    base = getattr(_Decimal, name)

    def op(self, other):
        other = _lift(other)
        if other is None:
            return NotImplemented
        result = base(self, other)
        if result is NotImplemented:
            return NotImplemented
        return Dec(result) if type(result) is _Decimal else result
    op.__name__ = name
    return op


def _compare(name):
    base = getattr(_Decimal, name)

    def op(self, other):
        other = _lift(other)
        if other is None:
            return NotImplemented
        return base(self, other)
    op.__name__ = name
    return op


class Dec(_Decimal):
    __slots__ = ()

    def __new__(cls, value='0', context=None):
        _engage()
        if isinstance(value, float):
            value = repr(float(value))
        return _Decimal.__new__(cls, value, context)

    def __repr__(self):
        return 'Dec(%r)' % str(self)

    def __hash__(self):
        try:
            number = float(self)
            if _Decimal(repr(number)) == _Decimal(self):
                return hash(number)
        except (OverflowError, ValueError):
            pass
        return _Decimal.__hash__(self)

    __eq__ = _compare('__eq__')
    __lt__ = _compare('__lt__')
    __le__ = _compare('__le__')
    __gt__ = _compare('__gt__')
    __ge__ = _compare('__ge__')

    def __ne__(self, other):
        result = self.__eq__(other)
        return result if result is NotImplemented else not result

    __add__ = _binary('__add__')
    __radd__ = _binary('__radd__')
    __sub__ = _binary('__sub__')
    __rsub__ = _binary('__rsub__')
    __mul__ = _binary('__mul__')
    __rmul__ = _binary('__rmul__')
    __truediv__ = _binary('__truediv__')
    __rtruediv__ = _binary('__rtruediv__')
    __pow__ = _binary('__pow__')
    __rpow__ = _binary('__rpow__')

    def _floored(self, other, reverse):
        other = _lift(other)
        if other is None:
            return NotImplemented
        a, b = (other, self) if reverse else (self, other)
        a = _Decimal(a)
        b = _Decimal(b)
        quotient = (a / b).to_integral_value('ROUND_FLOOR')
        return quotient, a - quotient * b

    def __floordiv__(self, other):
        found = self._floored(other, False)
        return found if found is NotImplemented else Dec(found[0])

    def __rfloordiv__(self, other):
        found = self._floored(other, True)
        return found if found is NotImplemented else Dec(found[0])

    def __mod__(self, other):
        found = self._floored(other, False)
        return found if found is NotImplemented else Dec(found[1])

    def __rmod__(self, other):
        found = self._floored(other, True)
        return found if found is NotImplemented else Dec(found[1])

    def __divmod__(self, other):
        found = self._floored(other, False)
        return found if found is NotImplemented else (Dec(found[0]), Dec(found[1]))

    def __rdivmod__(self, other):
        found = self._floored(other, True)
        return found if found is NotImplemented else (Dec(found[0]), Dec(found[1]))

    def __neg__(self):
        return Dec(_Decimal.__neg__(self))

    def __pos__(self):
        return Dec(_Decimal.__pos__(self))

    def __abs__(self):
        return Dec(_Decimal.__abs__(self))

    def __round__(self, digits=None):
        if digits is None:
            return _Decimal.__round__(self)
        return Dec(_Decimal.__round__(self, digits))

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self
