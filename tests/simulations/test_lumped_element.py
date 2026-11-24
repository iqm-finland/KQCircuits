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

import pytest

from kqcircuits.elements.waveguide_coplanar import WaveguideCoplanar
from kqcircuits.pya_resolver import pya
from kqcircuits.simulations.lumped_element import LumpedElement
from kqcircuits.simulations.simulation import Simulation

Y = 500  # the waveguide's centre line in the default 1000 um x 1000 um box


def _r1(**kwargs):
    return LumpedElement("R1", pya.DPoint(0, 0), pya.DPoint(0, 6), resistance=50, **kwargs)


@pytest.mark.parametrize(
    "kwargs",
    [
        {},  # no R, L or C
        {"resistance": -1},
        {"resistance": 50, "rlc_type": "Series"},  # Ansys calls it "Serial"
        {"resistance": 50, "etch_width": 0},
    ],
)
def test_invalid_arguments_raise(kwargs):
    with pytest.raises(ValueError):
        LumpedElement("X", pya.DPoint(0, 0), pya.DPoint(0, 6), **kwargs)


def test_current_start_and_end_must_differ():
    with pytest.raises(ValueError, match="differ"):
        LumpedElement("X", pya.DPoint(1, 2), pya.DPoint(1, 2), resistance=50)


def test_as_dict_returns_all_attributes():
    data = _r1(z=0.2).as_dict()
    assert data["name"] == "R1"
    assert data["type"] == "LumpedElement"
    assert (data["current_start"], data["current_end"]) == (pya.DPoint(0, 0), pya.DPoint(0, 6))
    assert (data["resistance"], data["inductance"], data["capacitance"]) == (50.0, None, None)
    assert data["rlc_type"] == "Parallel"
    assert data["z"] == 0.2 and data["face"] == 0 and data["etch_width"] is None
    assert "polygon" not in data


def test_equality_and_hash():
    assert _r1() == _r1()
    assert hash(_r1()) == hash(_r1())
    assert _r1() != LumpedElement("R2", pya.DPoint(0, 0), pya.DPoint(0, 6), resistance=50)
    assert _r1() != _r1(z=0.2)
    assert _r1() != "R1"


def test_etch_polygon_is_a_trace_along_the_current_line():
    assert _r1().get_etch_polygon() == pya.DPolygon()
    assert _r1(etch_width=2).get_etch_polygon().bbox() == pya.DBox(-1, 0, 1, 6)


def _waveguide_sim(get_simulation, *elements):
    """A straight CPW along y = Y across the box with the given lumped elements (functions of the simulation)."""

    class _LumpedSim(Simulation):
        def build(self):
            left, right = pya.DPoint(self.box.left, Y), pya.DPoint(self.box.right, Y)
            self.insert_cell(WaveguideCoplanar, path=pya.DPath([left, right], 0), a=self.a, b=self.b)
            self.lumped_elements += [element(self) for element in elements]

    return get_simulation(_LumpedSim, name="lumped_sim")


def _shunt(sim, **kwargs):
    """From the centre conductor to the ground across the upper gap."""
    return LumpedElement(
        "Shunt", pya.DPoint(300, Y + sim.a / 2), pya.DPoint(300, Y + sim.a / 2 + sim.b), resistance=50, **kwargs
    )


def test_polygon_is_spanned_by_the_metal_edges_at_the_current_line(get_simulation):
    simulation = _waveguide_sim(get_simulation, _shunt)
    a, b = simulation.a, simulation.b
    data = simulation.get_simulation_data()["lumped_elements"]
    assert len(data) == 1
    assert data[0]["name"] == "Shunt" and data[0]["type"] == "LumpedElement"
    assert data[0]["current_start"] == pytest.approx([300, Y + a / 2, 0.0])  # z resolved from face 0
    assert data[0]["current_end"] == pytest.approx([300, Y + a / 2 + b, 0.0])
    polygon = data[0]["polygon"]
    assert len(polygon) == 4 and {p[2] for p in polygon} == {0.0}
    # the edges of the centre conductor and of the ground along the waveguide, as for an InternalPort
    assert sorted(p[1] for p in polygon) == pytest.approx([Y + a / 2] * 2 + [Y + a / 2 + b] * 2)
    assert pya.DPolygon([pya.DPoint(p[0], p[1]) for p in polygon]).area() > 0  # not self-intersecting
    assert (data[0]["resistance"], data[0]["inductance"], data[0]["capacitance"]) == (50.0, None, None)


def test_etch_width_cuts_the_conductor_for_a_series_element(get_simulation):
    def series(sim):
        return LumpedElement("Rs", pya.DPoint(498, Y), pya.DPoint(502, Y), resistance=10, etch_width=sim.a, z=0.0)

    simulation = _waveguide_sim(get_simulation, series)
    a = simulation.a
    polygon = simulation.get_simulation_data()["lumped_elements"][0]["polygon"]
    corners = [c for p in sorted((p[0], p[1]) for p in polygon) for c in p]
    assert corners == pytest.approx([498, Y - a / 2, 498, Y + a / 2, 502, Y - a / 2, 502, Y + a / 2])


def test_current_line_off_metal_edges_raises(get_simulation):
    def floating(_):
        return LumpedElement("Off", pya.DPoint(300, 100), pya.DPoint(300, 120), resistance=50)

    with pytest.raises(ValueError, match="'Off'.*metal edges"):
        _waveguide_sim(get_simulation, floating)


def test_duplicate_names_raise(get_simulation):
    with pytest.raises(ValueError, match="unique"):
        _waveguide_sim(get_simulation, _shunt, _shunt)


def test_no_lumped_element_data_when_none_exist(get_simulation):
    simulation = get_simulation(Simulation, name="empty_sim")
    assert simulation.get_simulation_data()["lumped_elements"] == []


def test_lumped_elements_are_visualised_on_preview_layer(get_simulation):
    simulation = _waveguide_sim(get_simulation, _shunt)
    shapes = simulation.cell.shapes(simulation.layout.layer("lumped_elements"))
    all_shapes = list(shapes.each())
    # One polygon + one current-direction arrow + one text label per element
    assert len(all_shapes) == 3
    texts = [s.text_string for s in all_shapes if s.is_text()]
    assert texts == ["Shunt (Parallel) R=50Ohm"]
