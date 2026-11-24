# This code is part of KQCircuits
# Copyright (C) 2026 IQM Finland Oy
#
# This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public
# License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later
# version.
#
# This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied
# warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License along with this program. If not, see
# https://www.gnu.org/licenses/gpl-3.0.html.
#
# The software distribution should follow IQM trademark policy for open-source software
# (meetiqm.com/iqm-open-source-trademark-policy). IQM welcomes contributions to the code.
# Please see our contribution agreements for individuals (meetiqm.com/iqm-individual-contributor-license-agreement)
# and organizations (meetiqm.com/iqm-organization-contributor-license-agreement).

"""Lumped RLC elements for Ansys simulations.

A :class:`LumpedElement` is a 2D sheet carrying an Ansys *Lumped RLC* boundary. It connects two conductors through
an ideal R, L and/or C without creating a port or an excitation. The sheet polygon is produced in
:meth:`.LayeredSimulation._produce_lumped_element_data` from the metal edges at the ends of the current line.
"""

import re

from kqcircuits.pya_resolver import pya

RLC_TYPES = ("Parallel", "Serial")

_NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


class LumpedElement:
    """Sheet carrying a Lumped RLC boundary condition in Ansys.

    The element bridges two conductors like an :class:`.InternalPort`: ``current_start`` and ``current_end`` lie on
    metal edges at the element's altitude (for example on the centre conductor and on the ground across a CPW gap).
    The sheet is the quadrilateral spanned by these two edges, and the current line from ``current_start`` to
    ``current_end`` fixes the reference direction of the element's current and voltage.

    Args:
        name: Unique identifier, used in Ansys object and boundary names.
        current_start: Start point of the current line, on a metal edge.
        current_end: End point of the current line, on another metal edge.
        resistance: Resistance in Ohms, or ``None`` to leave R out.
        inductance: Inductance in Henrys, or ``None`` to leave L out.
        capacitance: Capacitance in Farads, or ``None`` to leave C out.
        rlc_type: ``"Parallel"`` or ``"Serial"``.
        z: z-coordinate of the sheet, or None to use 'face' parameter to detect the z-coordinate.
        face: Face index or face id on which the element sits.
        etch_width: Width of a trace from ``current_start`` to ``current_end`` on which the metal is etched away, or
            ``None`` to etch nothing. Etching cuts a conductor (e.g. for a series element) so that the ends of the
            current line lie on the new metal edges.
    """

    def __init__(
        self,
        name: str,
        current_start: pya.DPoint,
        current_end: pya.DPoint,
        resistance: float | None = None,
        inductance: float | None = None,
        capacitance: float | None = None,
        rlc_type: str = "Parallel",
        z: float | None = None,
        face=0,
        etch_width: float | None = None,
    ):
        if not _NAME_PATTERN.match(str(name)):
            raise ValueError(f"Invalid lumped element name '{name}': use letters, digits and underscores only.")
        if rlc_type not in RLC_TYPES:
            raise ValueError(f"Lumped element '{name}': rlc_type must be one of {RLC_TYPES}, got '{rlc_type}'.")
        values = {"resistance": resistance, "inductance": inductance, "capacitance": capacitance}
        if all(v is None for v in values.values()):
            raise ValueError(f"Lumped element '{name}': give at least one of resistance, inductance, capacitance.")
        for key, value in values.items():
            if value is not None and not value > 0:
                raise ValueError(f"Lumped element '{name}': {key} must be positive (use None to leave it out).")
        if current_start == current_end:
            raise ValueError(f"Lumped element '{name}': current_start and current_end must differ.")
        if etch_width is not None and not etch_width > 0:
            raise ValueError(f"Lumped element '{name}': etch_width must be positive (use None to etch nothing).")

        self.name = str(name)
        self.current_start = pya.DPoint(current_start.x, current_start.y)
        self.current_end = pya.DPoint(current_end.x, current_end.y)
        self.resistance = None if resistance is None else float(resistance)
        self.inductance = None if inductance is None else float(inductance)
        self.capacitance = None if capacitance is None else float(capacitance)
        self.rlc_type = rlc_type
        self.z = z
        self.face = face
        self.etch_width = None if etch_width is None else float(etch_width)
        self.type = type(self).__name__

    def as_dict(self):
        """Returns attributes as a dictionary."""
        return vars(self)

    def _key(self):
        """Helper function for creating unique hashable object used in __eq__ and __hash__"""
        return (type(self), frozenset(self.as_dict().items()))

    def __eq__(self, other):
        if not hasattr(other, "_key"):
            return False
        return self._key() == other._key()

    def __hash__(self):
        return hash(self._key())

    def get_etch_polygon(self):
        """Returns the polygon under which the metal is etched away, or an empty polygon if etch_width is None."""
        if self.etch_width is None:
            return pya.DPolygon()
        d = self.current_end - self.current_start
        v = (0.5 * self.etch_width / d.length()) * pya.DVector(-d.y, d.x)
        return pya.DPolygon(
            [self.current_start - v, self.current_start + v, self.current_end + v, self.current_end - v]
        )
