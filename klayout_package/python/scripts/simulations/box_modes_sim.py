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

import sys
import logging
from pathlib import Path

from kqcircuits.pya_resolver import pya
from kqcircuits.simulations.simulation import Simulation
from kqcircuits.util.parameters import Param, pdt
from kqcircuits.util.export_helper import (
    create_or_empty_tmp_directory,
    get_active_or_new_layout,
    open_with_klayout_or_default_application,
)
from kqcircuits.simulations.export.elmer.elmer_solution import ElmerEigenmodeSolution
from kqcircuits.simulations.export.ansys.ansys_solution import AnsysEigenmodeSolution
from kqcircuits.simulations.export.simulation_export import export_simulation_oas
from kqcircuits.simulations.export.elmer.elmer_export import export_elmer
from kqcircuits.simulations.export.ansys.ansys_export import export_ansys

# from kqcircuits.chips.demo_twoface import DemoTwoface


class ChipBoxSim(Simulation):
    """Simulation class with added sample holder geometry to simulate box modes"""

    bottom_cavity_box = Param(pdt.TypeShape, "Bottom cavity box", pya.DBox(8000))
    bottom_cavity_height = Param(pdt.TypeDouble, "Bottom cavity box height", 2000)

    pcb_gap = Param(pdt.TypeDouble, "Gap between chip and PCB", 200)
    bond_height = Param(pdt.TypeDouble, "Bonding wire height", 200)
    bond_length = Param(pdt.TypeDouble, "Bonding wire length", 500)
    bond_diameter = Param(pdt.TypeDouble, "Bonding wire diameter", 25)
    n_bonds_per_edge = Param(pdt.TypeInt, "Number of bonds per edge", 24)

    def build(self):
        """Builds the chip geometry."""
        # one could insert chip design here (centered at origin), but we only introduce solid shape of indium bump
        # self.insert_cell(DemoTwoface, trans=pya.DTrans(x=-5000, y=-5000), with_gnd_bumps=True, n=8)
        self.cell.shapes(self.get_layer("indium_bump", 0)).insert(
            self.ith_value(self.substrate_box, 1).enlarged(-1000).to_itype(self.layout.dbu)
        )

    def create_geometry(self):
        """Creates the simulation geometry including chip (defined in 'build' method) and a sample holder."""
        super().create_geometry()

        # insert bottom cavity
        self.insert_layer(
            "bottom_cavity",
            pya.Region(self.bottom_cavity_box.to_itype(self.layout.dbu)),
            -self.ith_value(self.substrate_height, 0) - self.bottom_cavity_height,
            -self.ith_value(self.substrate_height, 0),
            material="vacuum",
        )

        # insert PCB
        pcb_region = pya.Region(self.box.to_itype(self.layout.dbu)) - pya.Region(
            self.ith_value(self.substrate_box, 0).enlarged(self.pcb_gap).to_itype(self.layout.dbu)
        )
        self.insert_layer(
            "pcb_wafer",
            pcb_region,
            -self.ith_value(self.substrate_height, 0),
            0.0,
            material="silicon",
        )
        self.insert_layer(
            "pcb_metal",
            pcb_region,
            0.0,
            0.0,
            material="pec",
        )

        # insert wire bonds between PCB and chip
        w = self.ith_value(self.substrate_box, 0).width() / 2
        d = 2 * w / (self.n_bonds_per_edge + 1)
        l = self.bond_length / 2
        bond_edges = [
            pya.DEdge((i + 1) * d - w, w - l, (i + 1) * d - w, w + l).transformed(pya.DTrans(rot=r))
            for i in range(self.n_bonds_per_edge)
            for r in range(4)
        ]

        bond_rise_region = pya.Region()
        bond_bridge_region = pya.Region()
        for edge in bond_edges:
            bond_rise_region += pya.Region(
                pya.DBox(edge.p1, edge.p1).enlarged(self.bond_diameter / 2).to_itype(self.layout.dbu)
            )
            bond_rise_region += pya.Region(
                pya.DBox(edge.p2, edge.p2).enlarged(self.bond_diameter / 2).to_itype(self.layout.dbu)
            )
            bond_bridge_region += pya.Region(
                pya.DBox(edge.p1, edge.p2).enlarged(self.bond_diameter / 2).to_itype(self.layout.dbu)
            )
        self.insert_layer(
            "bond_rise",
            bond_rise_region,
            0.0,
            self.bond_height,
            material="pec",
        )
        self.insert_layer(
            "bond_bridge",
            bond_bridge_region,
            self.bond_height,
            self.bond_height + self.bond_diameter,
            material="pec",
        )


path = create_or_empty_tmp_directory(Path(__file__).stem + "_output")
logging.basicConfig(level=logging.WARN, stream=sys.stdout)
layout = get_active_or_new_layout()

use_elmer = True

# create solution instance
if use_elmer:
    solution = ElmerEigenmodeSolution(
        mesh_size={"global_max": 500},
        linear_system_method="mumps",  # umfpack could work if you don't have mumps
        use_multigrid_solver=False,
        n_modes=10,
        min_frequency=1,
    )
else:
    solution = AnsysEigenmodeSolution(
        max_delta_f=0.05,
        n_modes=10,
        min_frequency=1.0,
        maximum_passes=20,
        integrate_energies=True,
        mesh_size={"*gap": 20},
    )

# create simulation instances
sim_parameters = {
    "name": "flip_chip_box",
    "box": pya.DBox(12000),
    "face_stack": ["1t1", "2b1", []],
    "upper_box_height": 1000,
    "substrate_box": [pya.DBox(10000), pya.DBox(7000)],
}
simulations = [(ChipBoxSim(layout, **sim_parameters), solution)]

# export simulations
if use_elmer:
    workflow = {
        "run_gmsh_gui": True,
        "run_elmergrid": True,
        "run_elmer": True,
        "run_paraview": False,
        "python_executable": "python",
        "gmsh_n_threads": -1,  #  Number of omp threads in gmsh
        "elmer_n_processes": 1,  # Number of dependent processes (tasks) in elmer
        "elmer_n_threads": 1,  # Number of omp threads per process in elmer
    }
    export_elmer(simulations, path=path, workflow=workflow)
else:
    export_ansys(simulations, path=path, exit_after_run=False)

# export and view oas
open_with_klayout_or_default_application(export_simulation_oas(simulations, path))
