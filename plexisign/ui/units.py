"""Metric / Imperial presentation of length values.

Geometry, documents and cutter settings are always stored in millimetres.
This module converts only the numbers shown in and edited through length
spin boxes; speed, force and other non-length values are never registered.
"""

from __future__ import annotations

MM_PER_INCH = 25.4

SYSTEMS = (("metric", "Millimetres (mm)"), ("imperial", "Inches (in)"))


class UnitManager:
    """Keep a set of QDoubleSpinBoxes displaying one selected unit system.

    Each registered spin box stores its display value, while the exact
    millimetre value is retained here.  Switching systems therefore never
    accumulates rounding drift.
    """

    def __init__(self, system="metric"):
        self.system = system
        self._spins = {}
        self._mm = {}
        self._updating = False

    @property
    def imperial(self):
        return self.system == "imperial"

    @property
    def factor(self):
        """Millimetres per displayed unit."""
        return MM_PER_INCH if self.imperial else 1.0

    def suffix(self):
        return " in" if self.imperial else " mm"

    def _decimals(self, base):
        return max(2, int(base) + 1) if self.imperial else int(base)

    def register(self, spin, lo, hi, decimals=2, step=1.0, value=None):
        """Register a length spin box whose ranges and step are in mm."""
        if value is None:
            value = spin.value()
        self._spins[spin] = (float(lo), float(hi), int(decimals), float(step))
        self._mm[spin] = float(value)
        self._apply(spin)
        spin.valueChanged.connect(lambda *_: self._edited(spin))
        return spin

    def _apply(self, spin):
        lo, hi, decimals, step = self._spins[spin]
        was = spin.blockSignals(True)
        try:
            f = self.factor
            spin.setDecimals(self._decimals(decimals))
            spin.setRange(lo / f, hi / f)
            spin.setSingleStep(step / f)
            spin.setSuffix(self.suffix())
            spin.setValue(self._mm[spin] / f)
        finally:
            spin.blockSignals(was)

    def _edited(self, spin):
        if self._updating:
            return
        self._mm[spin] = float(spin.value()) * self.factor

    def set_system(self, system):
        if system not in ("metric", "imperial") or system == self.system:
            return
        self.system = system
        self._updating = True
        try:
            for spin in self._spins:
                self._apply(spin)
        finally:
            self._updating = False

    def set_mm(self, spin, value):
        """Show ``value`` (mm) without changing the stored document value."""
        value = float(value)
        self._mm[spin] = value
        if spin not in self._spins:
            spin.setValue(value)
            return
        was = spin.blockSignals(True)
        try:
            spin.setValue(value / self.factor)
        finally:
            spin.blockSignals(was)

    def mm(self, spin):
        return self._mm.get(spin, float(spin.value()))

    def display(self, mm):
        return float(mm) / self.factor

    def label(self, mm, decimals=1):
        return f"{self.display(mm):.{decimals}f} {self.suffix().strip()}"

    def step_mm(self, spin):
        spec = self._spins.get(spin)
        return spec[3] if spec else 1.0
