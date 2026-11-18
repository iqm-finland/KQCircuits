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

A :class:`LumpedElement` is a 2D sheet inside the simulation domain that carries an Ansys *Lumped RLC* boundary.
It is deliberately **not** a :class:`~kqcircuits.simulations.port.Port`: it creates no terminal, no S-parameter row
and no new excitation. It only connects the two conductors that its polygon touches through an ideal R, L and/or C.
"""

import re
from math import cos, sin, radians

from kqcircuits.elements.element import resolve_face
from kqcircuits.pya_resolver import pya

RLC_TYPES = ("Parallel", "Serial")
ANSYS_TOOLS_WITH_LUMPED_RLC = ("hfss", "eigenmode", "current", "voltage")
LUMPED_ELEMENT_PREVIEW_LAYER = pya.LayerInfo(9910, 0, "lumped_element_preview")

_NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_UNITS = (("resistance", "R", "Ohm"), ("inductance", "L", "H"), ("capacitance", "C", "F"))


def line_extent_in_polygon(points, center, direction, tolerance=1e-9):
    """Returns ``(t_min, t_max)`` such that ``center + t * direction`` hits the polygon boundary.

    Pure-python helper (no KLayout objects) so that the geometry can be unit tested on its own.

    Args:
        points: polygon hull as a list of ``(x, y)`` tuples
        center: ``(x, y)`` point inside the polygon
        direction: ``(dx, dy)`` unit vector

    Raises:
        ValueError: if the line does not cross the boundary on both sides of ``center``.
    """
    cx, cy = center
    dx, dy = direction
    ts = []
    for i, (px, py) in enumerate(points):
        qx, qy = points[(i + 1) % len(points)]
        ex, ey = qx - px, qy - py
        denominator = dx * ey - dy * ex  # cross(direction, edge)
        if abs(denominator) <= tolerance * (abs(ex) + abs(ey)):
            continue  # edge is parallel to the current direction
        wx, wy = px - cx, py - cy
        t = (wx * ey - wy * ex) / denominator  # position along the current line
        s = (wx * dy - wy * dx) / denominator  # position along the edge (0..1 means the edge is hit)
        if -tolerance <= s <= 1 + tolerance:
            ts.append(t)
    if not ts or min(ts) >= 0 or max(ts) <= 0:
        raise ValueError("The line through the center point does not cross the polygon on both sides.")
    return min(ts), max(ts)


def _to_dpolygon(shape):
    if isinstance(shape, pya.DPolygon):
        return shape.dup()
    if isinstance(shape, (pya.DBox, pya.DSimplePolygon)):
        return pya.DPolygon(shape)
    return pya.DPolygon(list(shape))  # list of DPoints


def _to_unit_vector(direction):
    if isinstance(direction, (int, float)):
        angle = radians(direction)
        return pya.DVector(cos(angle), sin(angle))
    vector = pya.DVector(direction.x, direction.y)
    if vector.length() == 0:
        raise ValueError("current_direction must be a non-zero vector.")
    return vector * (1.0 / vector.length())


def _snap(point, dbu):
    return point.to_itype(dbu).to_dtype(dbu) if dbu else point


class LumpedElement:
    """Polygon carrying a Lumped RLC boundary condition in Ansys HFSS.

    The polygon is created as a sheet on the metal level of ``face`` and must bridge two conductors: two of its
    edges have to touch metal (for example the centre conductor and the ground plane across a CPW gap). The current
    line runs across the sheet from ``current_start`` to ``current_end``; it fixes the reference direction of the
    element's current and voltage. For a passive R, L, C the impedance does not depend on it, but signs of
    post-processed currents/voltages do.

    Args:
        name: Unique identifier. Used in Ansys object, boundary and design-variable names, so letters, digits and
            underscores only.
        polygon: ``pya.DPolygon``, ``pya.DBox`` or a list of ``pya.DPoint`` in µm. No holes.
        resistance: Resistance in Ohms, or ``None`` to leave R out.
        inductance: Inductance in Henrys, or ``None`` to leave L out.
        capacitance: Capacitance in Farads, or ``None`` to leave C out.
        rlc_type: ``"Parallel"`` or ``"Serial"``. Components that are left out are open in parallel and absent
            (shorted) in series.
        current_direction: Angle in degrees (0 = +x, 90 = +y) or a ``pya.DVector``. The current line is the
            line through the centre of the polygon's bounding box in this direction, clipped to the polygon.
            Fine for convex shapes; for other shapes give ``current_start``/``current_end`` instead.
        current_start: Explicit start point of the current line (on the edge touching the "from" conductor).
        current_end: Explicit end point of the current line (on the edge touching the "to" conductor).
        face: Face index or face id on which the element sits.
        etch_metal: If True, metal under the polygon is removed, so the sheet edges coincide exactly with the
            metal edges. This lets you draw the element over a trace (series element) or let it overlap the
            conductors slightly. Note that the etch is part of the geometry for every export target.
    """

    def __init__(
        self,
        name: str,
        polygon,
        resistance: float | None = None,
        inductance: float | None = None,
        capacitance: float | None = None,
        rlc_type: str = "Parallel",
        current_direction=None,
        current_start: pya.DPoint | None = None,
        current_end: pya.DPoint | None = None,
        face=0,
        etch_metal: bool = True,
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
        if (current_start is None) != (current_end is None):
            raise ValueError(f"Lumped element '{name}': give both current_start and current_end.")
        if (current_start is None) == (current_direction is None):
            raise ValueError(f"Lumped element '{name}': give either current_direction or current_start/current_end.")

        self.name = str(name)
        self.polygon = _to_dpolygon(polygon)
        if self.polygon.holes() > 0 or self.polygon.area() <= 0:
            raise ValueError(f"Lumped element '{name}': the polygon must have a positive area and no holes.")
        self.resistance = None if resistance is None else float(resistance)
        self.inductance = None if inductance is None else float(inductance)
        self.capacitance = None if capacitance is None else float(capacitance)
        self.rlc_type = rlc_type
        self.current_direction = None if current_direction is None else _to_unit_vector(current_direction)
        self.current_start = None if current_start is None else pya.DPoint(current_start.x, current_start.y)
        self.current_end = None if current_end is None else pya.DPoint(current_end.x, current_end.y)
        self.face = face
        self.etch_metal = etch_metal

        self.current_line()  # fail early if the current line can't be determined

    def snapped_polygon(self, dbu=None):
        """The polygon, optionally snapped to the layout grid so it matches the (etched) metal edges exactly."""
        return self.polygon.to_itype(dbu).to_dtype(dbu) if dbu else self.polygon

    def current_line(self, dbu=None):
        """Returns ``(start, end)`` of the current line as ``pya.DPoint``."""
        if self.current_direction is None:
            return _snap(self.current_start, dbu), _snap(self.current_end, dbu)

        polygon = self.snapped_polygon(dbu)
        center = polygon.bbox().center()
        if not polygon.inside(center):
            raise ValueError(
                f"Lumped element '{self.name}': the bounding box centre is outside the polygon, so the current line "
                "can't be derived from current_direction. Give current_start and current_end instead."
            )
        d = self.current_direction
        points = [(p.x, p.y) for p in polygon.each_point_hull()]
        t_min, t_max = line_extent_in_polygon(points, (center.x, center.y), (d.x, d.y))
        return center + d * t_min, center + d * t_max

    def get_etch_polygon(self):
        """Polygon under which the metal is etched away (same interface as ``InternalPort.get_etch_polygon``)."""
        return self.polygon if self.etch_metal else pya.DPolygon()

    def label(self):
        values = [f"{symbol}={getattr(self, key):g}{unit}" for key, symbol, unit in _UNITS if getattr(self, key)]
        return f"{self.name} ({self.rlc_type}) " + ", ".join(values)

    def as_dict(self, z, dbu):
        """Returns the data written to the simulation json. Coordinates in µm, z is the sheet level."""
        start, end = self.current_line(dbu)
        return {
            "name": self.name,
            "polygon": [[p.x, p.y, z] for p in self.snapped_polygon(dbu).each_point_hull()],
            "current_start": [start.x, start.y, z],
            "current_end": [end.x, end.y, z],
            "rlc_type": self.rlc_type,
            "resistance": self.resistance,
            "inductance": self.inductance,
            "capacitance": self.capacitance,
        }

    def insert_preview(self, cell, layer_info=LUMPED_ELEMENT_PREVIEW_LAYER):
        """Draws the polygon, a current-direction arrow and a label on a preview-only layer."""
        shapes = cell.shapes(cell.layout().layer(layer_info))
        shapes.insert(self.polygon)
        start, end = self.current_line()
        shapes.insert(_arrow_polygon(start, end))
        center = self.polygon.bbox().center()
        shapes.insert(pya.DText(self.label(), pya.DTrans(center.x, center.y)))


def _arrow_polygon(start, end):
    vector = end - start
    length = vector.length()
    u = vector * (1.0 / length)
    n = pya.DVector(-u.y, u.x)
    shaft, head = 0.04 * length, 0.3 * length
    base = end - u * head
    return pya.DPolygon(
        [
            start + n * shaft,
            base + n * shaft,
            base + n * (3 * shaft),
            end,
            base - n * (3 * shaft),
            base - n * shaft,
            start - n * shaft,
        ]
    )


def get_lumped_element_data(simulation):
    """Returns the json data of all lumped elements of ``simulation`` (empty list if it has none)."""
    elements = getattr(simulation, "lumped_elements", None) or []
    if not elements:
        return []
    names = [e.name for e in elements]
    duplicates = sorted({n for n in names if names.count(n) > 1})
    if duplicates:
        raise ValueError(f"Lumped element names must be unique, duplicates: {duplicates}")

    z = simulation.face_z_levels()
    data = []
    for element in elements:
        face_id = resolve_face(element.face, simulation.face_ids)
        if face_id not in z:
            raise ValueError(f"Lumped element '{element.name}' is on face '{face_id}', which is not in face_stack.")
        data.append(element.as_dict(z[face_id][0], simulation.layout.dbu))
    return data


def lumped_elements_from_cell(cell, layer_info, **defaults):
    """Creates LumpedElements from shapes drawn in the KLayout GUI.

    Draw each element as a box, polygon or path on ``layer_info`` and place a text inside it on the same layer, e.g.
    ``R1 R=50 L=1e-9 type=Serial dir=90``. The first token is the name (optional). Recognised keys: ``R``, ``L``,
    ``C`` (SI units), ``type`` (Parallel/Serial), ``dir`` (current direction in degrees), ``face`` and ``etch``
    (0/1). Anything not in the label is taken from ``defaults`` (keyword arguments of :class:`LumpedElement`).
    """
    layer = cell.layout().layer(layer_info)
    polygons, texts = [], []
    iterator = cell.begin_shapes_rec(layer)
    while not iterator.at_end():
        shape, trans = iterator.shape(), iterator.dtrans()
        if shape.is_text():
            text = shape.dtext.transformed(trans)
            texts.append((text.string, pya.DPoint(text.x, text.y)))
        elif shape.is_polygon() or shape.is_box() or shape.is_path():
            polygons.append(shape.dpolygon.transformed(trans))
        iterator.next()

    value_keys = {"r": "resistance", "l": "inductance", "c": "capacitance"}
    elements = []
    for i, polygon in enumerate(polygons):
        labels = [string for string, position in texts if polygon.inside(position)]
        if len(labels) > 1:
            raise ValueError(f"Several labels {labels} inside one lumped element polygon.")
        kwargs = dict(defaults)
        name = f"LE{i + 1}"
        tokens = labels[0].split() if labels else []
        if tokens and "=" not in tokens[0]:
            name = tokens.pop(0)
        for token in tokens:
            key, _, value = token.partition("=")
            key = key.lower()
            if key in value_keys:
                kwargs[value_keys[key]] = float(value)
            elif key == "type":
                kwargs["rlc_type"] = value.capitalize()
            elif key == "dir":
                kwargs["current_direction"] = float(value)
            elif key == "face":
                kwargs["face"] = int(value) if value.isdigit() else value
            elif key == "etch":
                kwargs["etch_metal"] = value.lower() in ("1", "true", "yes")
            else:
                raise ValueError(f"Unknown key '{key}' in lumped element label '{labels[0]}'.")
        elements.append(LumpedElement(name, polygon, **kwargs))
    return elements
