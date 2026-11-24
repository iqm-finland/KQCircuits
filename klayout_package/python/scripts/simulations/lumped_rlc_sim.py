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

"""HFSS driven-terminal example with lumped RLC elements that are not ports.

A straight CPW between two edge ports carries
  * a 10 Ohm series resistor cut into the centre conductor, current along +x, and
  * a 1 kOhm || 100 fF shunt from the centre conductor to the upper ground, current along +y.
Only ports 1 and 2 appear in the S-matrix; the two elements are boundaries.
"""

from pathlib import Path

from kqcircuits.elements.waveguide_coplanar import WaveguideCoplanar
from kqcircuits.pya_resolver import pya
from kqcircuits.simulations.export.ansys.ansys_export import export_ansys
from kqcircuits.simulations.export.simulation_export import export_simulation_oas
from kqcircuits.simulations.lumped_element import LumpedElement
from kqcircuits.simulations.port import EdgePort
from kqcircuits.simulations.simulation import Simulation
from kqcircuits.util.export_helper import (
    create_or_empty_tmp_directory,
    get_active_or_new_layout,
    open_with_klayout_or_default_application,
)


class LumpedRlcSim(Simulation):
    def build(self):
        y = self.box.center().y
        left, right = pya.DPoint(self.box.left, y), pya.DPoint(self.box.right, y)
        self.insert_cell(WaveguideCoplanar, path=pya.DPath([left, right], 0), a=self.a, b=self.b)
        self.ports += [EdgePort(1, left), EdgePort(2, right)]

        x_series = self.box.center().x - 100
        x_shunt = self.box.center().x + 100

        # Series element: etch_width removes a 4 um long piece of the centre conductor along the current line, so
        # current_start and current_end lie on the two new trace ends; the sheet fills the cut.
        self.lumped_elements.append(
            LumpedElement(
                "Rseries",
                pya.DPoint(x_series - 2, y),  # +x: from the port-1 side to the port-2 side
                pya.DPoint(x_series + 2, y),
                resistance=10.0,
                etch_width=self.a,
            )
        )
        # Shunt element: from the centre conductor's upper edge to the ground across the upper gap. The sheet spans
        # the metal edges at these points, i.e. the gap along the whole waveguide.
        self.lumped_elements.append(
            LumpedElement(
                "Shunt",
                pya.DPoint(x_shunt, y + self.a / 2),  # +y: from the centre conductor to ground
                pya.DPoint(x_shunt, y + self.a / 2 + self.b),
                resistance=1e3,
                capacitance=100e-15,
                rlc_type="Parallel",
            )
        )


sim_parameters = {
    "name": "lumped_rlc",
    "box": pya.DBox(pya.DPoint(0, 0), pya.DPoint(1000, 1000)),
    "port_size": 200,
}

dir_path = create_or_empty_tmp_directory(Path(__file__).stem + "_output")
layout = get_active_or_new_layout()
simulations = [LumpedRlcSim(layout, **sim_parameters)]

export_ansys(
    simulations,
    path=dir_path,
    ansys_tool="hfss",
    frequency=5,
    sweep_start=1,
    sweep_end=10,
    sweep_count=91,
    exit_after_run=True,
)
open_with_klayout_or_default_application(export_simulation_oas(simulations, dir_path))
