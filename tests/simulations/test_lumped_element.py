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

from math import sqrt

import pytest

from kqcircuits.pya_resolver import pya
from kqcircuits.simulations.lumped_element import LumpedElement, line_extent_in_polygon, lumped_elements_from_cell


def _xy(start, end):
    return start.x, start.y, end.x, end.y


def test_line_extent_diagonal_through_square():
    square = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    t_min, t_max = line_extent_in_polygon(square, (0, 0), (1 / sqrt(2), 1 / sqrt(2)))
    assert (t_min, t_max) == pytest.approx((-sqrt(2), sqrt(2)))


def test_current_line_from_angle_spans_the_box():
    element = LumpedElement("R1", pya.DBox(0, 0, 10, 4), resistance=50, current_direction=0)
    assert _xy(*element.current_line()) == pytest.approx((0, 2, 10, 2))


def test_vector_direction_matches_angle_and_reversal_swaps_ends():
    box = pya.DBox(0, 0, 4, 10)
    up = LumpedElement("A", box, inductance=1e-9, current_direction=90).current_line()
    up_vector = LumpedElement("B", box, inductance=1e-9, current_direction=pya.DVector(0, 3)).current_line()
    down = LumpedElement("C", box, inductance=1e-9, current_direction=270).current_line()
    assert _xy(*up) == pytest.approx((2, 0, 2, 10), abs=1e-9)
    assert _xy(*up_vector) == pytest.approx(_xy(*up), abs=1e-9)
    assert _xy(*down) == pytest.approx((2, 10, 2, 0), abs=1e-9)


def test_explicit_current_points_are_kept():
    element = LumpedElement(
        "C1", pya.DBox(0, 0, 10, 4), capacitance=1e-15, current_start=pya.DPoint(3, 0), current_end=pya.DPoint(3, 4)
    )
    assert _xy(*element.current_line()) == (3, 0, 3, 4)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"current_direction": 0},  # no R, L or C
        {"resistance": 50},  # no current direction
        {"resistance": -1, "current_direction": 0},
        {"resistance": 50, "rlc_type": "Series", "current_direction": 0},  # Ansys calls it "Serial"
        {"resistance": 50, "current_direction": 0, "current_start": pya.DPoint(0, 0), "current_end": pya.DPoint(1, 0)},
    ],
)
def test_invalid_arguments_raise(kwargs):
    with pytest.raises(ValueError):
        LumpedElement("X", pya.DBox(0, 0, 10, 4), **kwargs)


def test_as_dict_adds_z_and_snaps_to_grid():
    element = LumpedElement("R1", pya.DBox(0.0004, 0, 10, 4), resistance=50, current_direction=0)
    data = element.as_dict(z=0.2, dbu=0.001)
    assert {p[2] for p in data["polygon"]} == {0.2}
    assert min(p[0] for p in data["polygon"]) == 0.0
    assert data["current_start"] == pytest.approx([0, 2, 0.2])
    assert data["current_end"] == pytest.approx([10, 2, 0.2])
    assert (data["resistance"], data["inductance"], data["capacitance"]) == (50.0, None, None)


def test_elements_from_gui_layer_with_labels():
    layout = pya.Layout()
    cell = layout.create_cell("top")
    layer_info = pya.LayerInfo(250, 0)
    shapes = cell.shapes(layout.layer(layer_info))
    shapes.insert(pya.DBox(0, 0, 10, 4))
    shapes.insert(pya.DText("Rgui R=50 C=2e-15 type=serial dir=0", pya.DTrans(5, 2)))
    shapes.insert(pya.DBox(20, 0, 24, 10))  # no label: everything from defaults

    elements = lumped_elements_from_cell(cell, layer_info, inductance=1e-9, current_direction=90)
    by_name = {e.name: e for e in elements}
    assert by_name["Rgui"].resistance == 50 and by_name["Rgui"].capacitance == 2e-15
    assert by_name["Rgui"].rlc_type == "Serial" and by_name["Rgui"].inductance == 1e-9
    unlabeled = next(e for e in elements if e.name != "Rgui")
    assert _xy(*unlabeled.current_line()) == pytest.approx((22, 0, 22, 10), abs=1e-9)
