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

"""Capacitance simulation of a Manhattan-style junction imported from a GDS file.

This script first creates a GDS file with Manhattan-single-junction-like geometry: two junction pads with leads, and
two crossing junction arms. Each crossing arm is divided into several GDS layers that are successively inset so that
the arms can be modeled as pec metals with a stacked 45-degree rise at their edges. Each arm is covered by a
dielectric layer, so that the arms remain electrically isolated where they cross. The simulation is then created
from the GDS file using `JunctionGdsSimulation` (subclass of `GdsSimulation`) and exported as an Elmer capacitance
simulation.
"""

import logging
import sys
from pathlib import Path
from math import sqrt

from kqcircuits.pya_resolver import pya
from kqcircuits.simulations.export.ansys.ansys_export import export_ansys
from kqcircuits.simulations.export.ansys.ansys_solution import AnsysQ3dSolution
from kqcircuits.simulations.export.elmer.elmer_export import export_elmer
from kqcircuits.simulations.export.elmer.elmer_solution import ElmerCapacitanceSolution
from kqcircuits.simulations.export.simulation_export import cross_combine, export_simulation_oas
from kqcircuits.simulations.gds_simulation import GdsSimulation
from kqcircuits.simulations.port import InternalPort
from kqcircuits.simulations.post_process import PostProcess
from kqcircuits.util.export_helper import (
    create_or_empty_tmp_directory,
    get_active_or_new_layout,
    open_with_klayout_or_default_application,
)
from kqcircuits.util.load_save_layout import save_layout

# Layers of the GDS file. The two crossing junction arms are each divided into `arm_layer_count` layers so that a
# stacked 45-degree rise can be modeled at the arm edges, and each arm is covered by a dielectric layer.
arm_layer_count = 5

gds_layer_dict = {
    "base_metal_addition": pya.LayerInfo(1, 500),
    "SIS_junction": pya.LayerInfo(2, 500),
    **{f"lower_arm_{i + 1}": pya.LayerInfo(3, i + 500) for i in range(arm_layer_count)},
    "lower_dielectric": pya.LayerInfo(4, 500),
    **{f"upper_arm_{i + 1}": pya.LayerInfo(5, i + 500) for i in range(arm_layer_count)},
    "upper_dielectric": pya.LayerInfo(6, 500),
}

# Thicknesses of the metal and dielectric layers, and the size of the simulation domain (um)
metal_thickness = 0.0  # base metal thickness, use zero because not relevant
pad_thickness = 0.0  # junction pad thickness, use zero because not relevant
arm_layer_thickness = 0.002  # each layer of the SIS junction 2 arms
arm_thickness = arm_layer_count * arm_layer_thickness  # total thickness of each SIS junction 2 arm
dielectric_thickness = 0.003  # dielectric covering each junction arm
substrate_height = 50.0
vacuum_height = 50.0
simulation_box = pya.DBox(50)

# Dimensions of the junction geometry (um)
pad_width = 12.0
pad_height = 6.0
pad_separation = 6.0
lead_width = 6.0
lead_length = 7.0
junction_width = 0.02
finger_overshoot = 1.0


def create_junction_gds(file_name):
    """Creates a GDS file with Manhattan-single-junction-like geometry.

    The file contains two junction pads with leads on 'base_metal_addition' and 'SIS_junction' layers, and two
    crossing diagonal junction arms. Each arm is divided into `arm_layer_count` layers that are successively inset by
    `arm_layer_thickness` to produce a stacked 45-degree rise at the arm edges, and each arm is covered by a
    dielectric layer. The arm and dielectric layers do not overlap the 'SIS_junction' layer.
    """

    def finger(x1, y1, x2, y2, width):
        """Returns a polygon of given width extending from p1 to p2."""
        p1, p2 = pya.DPoint(x1, y1), pya.DPoint(x2, y2)
        d = (p2 - p1) * (1.0 / (p2 - p1).length())
        v = pya.DVector(-d.y, d.x) * (width / 2)
        return pya.DPolygon([p1 + v, p2 + v, p2 - v, p1 - v])

    _layout = pya.Layout()
    _layout.dbu = 1e-4
    cell = _layout.create_cell("Junction")
    layers = {name: _layout.layer(info) for name, info in gds_layer_dict.items()}

    # junction pads and leads
    bottom_pad = pya.DBox(-pad_width / 2, -(pad_separation + pad_height) / 2, pad_width / 2, -pad_separation / 2)
    top_pad = pya.DBox(-pad_width / 2, pad_separation / 2, pad_width / 2, (pad_separation + pad_height) / 2)
    bottom_lead = pya.DBox(-lead_width / 2, bottom_pad.bottom - lead_length, lead_width / 2, bottom_pad.bottom)
    top_lead = pya.DBox(-lead_width / 2, top_pad.top, lead_width / 2, top_pad.top + lead_length)

    # pads on SIS junction layer, pads and leads on base metal addition layer
    for shape in [bottom_pad, top_pad]:
        cell.shapes(layers["SIS_junction"]).insert(shape)
    for shape in [bottom_pad, top_pad, bottom_lead, top_lead]:
        cell.shapes(layers["base_metal_addition"]).insert(shape)

    # crossing junction arms from inside the pads towards the middle of the gap, not overlapping the junction pads
    junction_region = pya.Region(bottom_pad.to_itype(_layout.dbu)) + pya.Region(top_pad.to_itype(_layout.dbu))
    v1, v2 = pad_separation / 2 + junction_width, finger_overshoot / sqrt(2)

    lower_arm_region = pya.Region(finger(-v1, -v1, v2, v2, junction_width).to_itype(_layout.dbu))
    upper_arm_region = pya.Region(finger(-v1, v1, v2, -v2, junction_width).to_itype(_layout.dbu))

    # arm layers with a stacked 45-degree rise at the edges, and dielectric layers covering the arms
    for i in range(arm_layer_count):
        inset = round(i * arm_layer_thickness / _layout.dbu)
        cell.shapes(layers[f"lower_arm_{i + 1}"]).insert(lower_arm_region.sized(-inset) - junction_region)
        cell.shapes(layers[f"upper_arm_{i + 1}"]).insert(upper_arm_region.sized(-inset) - junction_region)
    extension = round(dielectric_thickness / _layout.dbu)
    cell.shapes(layers["lower_dielectric"]).insert(lower_arm_region.sized(extension) - junction_region)
    cell.shapes(layers["upper_dielectric"]).insert(upper_arm_region.sized(extension) - junction_region)

    save_layout(str(file_name), _layout)


class JunctionGdsSimulation(GdsSimulation):
    """Capacitance simulation of a Manhattan-style junction imported from a GDS file.

    The metal stack from the substrate surface to the top is:
    - lead metal from the 'base_metal_addition' GDS layer, pec, `metal_thickness` thick
    - junction pads from the 'SIS_junction' GDS layer, pec, `junction_thickness` thick
    - lower junction arm from the 'lower_arm_*' GDS layers, pec, each `arm_layer_thickness` thick,
      stacked with a 45-degree rise at the edges
    - lower arm dielectric from the 'lower_dielectric' GDS layer, `dielectric_thickness` thick,
      covering the lower arm
    - upper junction arm from the 'upper_arm_*' GDS layers, pec, each `arm_layer_thickness` thick,
      stacked with a 45-degree rise at the edges, placed on top of the lower arm dielectric
    - upper arm dielectric from the 'upper_dielectric' GDS layer, `dielectric_thickness` thick,
      covering the upper arm

    The arm and dielectric layers do not overlap the 'SIS_junction' layer, and they are inserted as a drop-down
    stack-up starting at the top of the junction pads, so that each layer drops onto the layers underneath it.
    Because of the dielectric layer covering the lower arm, the crossing arms remain electrically isolated, and each
    arm is electrically connected to the junction pad it touches.
    """

    def region_from_gds(self, layer_name):
        """Returns a merged Region of all shapes in the given GDS layer."""
        return pya.Region(self.cell.begin_shapes_rec(self.layout.layer(gds_layer_dict[layer_name]))).merged()

    def build(self):
        # pec metals below the junction arms
        self.insert_layer(
            "lead_metal", self.region_from_gds("base_metal_addition"), 0.0, metal_thickness, material="pec"
        )
        self.insert_layer(
            "junction_pad_metal", self.region_from_gds("SIS_junction"), 0.0, pad_thickness, material="pec"
        )

        # stacked junction arms with a 45-degree rise at the edges, and dielectric layers covering the arms
        stack = [
            (
                self.region_from_gds(f"lower_arm_{i + 1}"),
                f"lower_arm_metal_{i + 1}",
                arm_layer_thickness,
                "pec",
            )
            for i in range(arm_layer_count)
        ]
        stack.append(
            (
                self.region_from_gds("lower_dielectric"),
                "lower_arm_dielectric",
                dielectric_thickness,
                "oxide",
            )
        )
        stack += [
            (
                self.region_from_gds(f"upper_arm_{i + 1}"),
                f"upper_arm_metal_{i + 1}",
                arm_layer_thickness,
                "pec",
            )
            for i in range(arm_layer_count)
        ]
        stack.append(
            (
                self.region_from_gds("upper_dielectric"),
                "upper_arm_dielectric",
                dielectric_thickness,
                "oxide",
            )
        )
        self.insert_drop_down_layers(stack, 0.0)

        # ports for exciting the two junction leads
        port_y = pad_separation / 2 + pad_height + lead_length / 2
        self.ports = [
            InternalPort(1, pya.DPoint(0, -port_y), z=0.0),
            InternalPort(2, pya.DPoint(0, port_y), z=0.0),
        ]

        # substrate and vacuum
        box_region = pya.Region(simulation_box.to_itype(self.layout.dbu))
        self.insert_layer("substrate", box_region, -substrate_height, 0.0, material="silicon")
        self.insert_layer("vacuum", box_region, 0.0, vacuum_height, material="vacuum")


# Prepare output directory and create the gds file
path = create_or_empty_tmp_directory(Path(__file__).stem + "_output")
logging.basicConfig(level=logging.WARN, stream=sys.stdout)
layout = get_active_or_new_layout()

use_elmer = True

gds_file = path / "junction_input.gds"
create_junction_gds(gds_file)

# Simulation parameters
sim_parameters = {
    "name": "junction_gds",
    "material_dict": "{'silicon': {'permittivity': 11.45}, 'oxide': {'permittivity': 4.0}}",
    "small_shape_area": arm_layer_thickness**2 / 2,
    "input_gds": str(gds_file),
}
simulations = [JunctionGdsSimulation(layout, **sim_parameters)]

if use_elmer:
    solution = ElmerCapacitanceSolution(
        mesh_size={
            "global_max": 20.0,
            "junction_pad_signal*": [0.5, 0.5, 0.5],
            "lower_arm_*": [0.03, 0.03, 0.5],
            "upper_arm_*": [0.03, 0.03, 0.5],
        },
        integrate_energies=True,
    )

    workflow = {
        "run_gmsh_gui": True,  # For GMSH: if true, the mesh is shown after it is done
        "run_elmergrid": True,
        "run_elmer": True,
        "run_paraview": False,  # this is visual view of the results
        "python_executable": "python",
        "gmsh_n_threads": -1,  # number of threads in gmsh, -1 uses all physical cores
        "elmer_n_processes": -1,  # number of processes in elmer, -1 uses all physical cores
        "elmer_n_threads": 1,  # number of omp threads per process
    }

    # Export elmer capacitance simulation
    export_elmer(
        cross_combine(simulations, solution),
        path=path,
        workflow=workflow,
        post_process=[PostProcess("produce_cmatrix_table.py"), PostProcess("produce_epr_table.py")],
    )
else:
    # Export ansys capacitance simulation
    export_ansys(
        cross_combine(simulations, AnsysQ3dSolution()),
        path=path,
    )

# Write and open oas file
open_with_klayout_or_default_application(export_simulation_oas(simulations, path))
