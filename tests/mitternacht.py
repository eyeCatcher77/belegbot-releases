"""pytest-Plugin (``-p tests.mitternacht``): Der Lauf geht über Mitternacht.

Beim Laden der Testdateien ist es 23:59:59 Uhr, beim ersten Test 00:00:01 Uhr am nächsten Tag. Danach läuft die Uhr
normal weiter. Gilt für App und Tests gleichermaßen, weil ``datetime`` vor deren Import ersetzt wird.
"""

from __future__ import annotations

import datetime as modul

_datum, _zeit = modul.date, modul.datetime
_vorher = _zeit.combine(_datum.today(), modul.time(23, 59, 59))        # steht still, bis alle Testdateien geladen sind
_versatz = None                                                        # danach: Abstand zur echten Uhr


class _WieEcht(type):
    def __instancecheck__(cls, wert) -> bool:
        return isinstance(wert, cls.__mro__[1])


class Zeit(_zeit, metaclass=_WieEcht):
    @classmethod
    def now(cls, tz=None):
        if _versatz is None:
            return _vorher.astimezone(tz) if tz else _vorher
        return _zeit.now(tz) + _versatz


class Datum(_datum, metaclass=_WieEcht):
    @classmethod
    def today(cls):
        return Zeit.now().date()


modul.date, modul.datetime = Datum, Zeit


def pytest_collection_finish(session) -> None:
    global _versatz
    _versatz = _vorher + modul.timedelta(seconds=2) - _zeit.now()
