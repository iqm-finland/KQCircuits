# This code is part of KQCircuits
# Copyright (C) 2025 IQM Finland Oy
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


import logging
import sys
from pathlib import Path

from kqcircuits.pya_resolver import pya
from kqcircuits.simulations.epr.double_pads import partition_regions, correction_cuts
from kqcircuits.simulations.export.ansys.ansys_export import export_ansys
from kqcircuits.simulations.export.elmer.elmer_export import export_elmer
from kqcircuits.simulations.export.simulation_export import export_simulation_oas
from kqcircuits.simulations.post_process import PostProcess
from kqcircuits.simulations.single_element_simulation import get_single_element_sim_class
from kqcircuits.util.export_helper import (
    create_or_empty_tmp_directory,
    get_active_or_new_layout,
    open_with_klayout_or_default_application,
)
from kqcircuits.simulations.export.cross_section.epr_correction_export import get_epr_correction_simulations
from kqcircuits.simulations.export.ansys.ansys_solution import AnsysEigenmodeSolution
from kqcircuits.simulations.export.elmer.elmer_solution import ElmerEPR3DSolution
from kqcircuits.simulations.export.elmer.mesh_size_helpers import refine_metal_edges
from kqcircuits.qubits.double_pads import DoublePads


use_ansys = False

# Correct the EPR of junction region using a 3D submodel instead of a 2D cross-section simulation
# The submodel simulation is quite heavy due to using realistic TLS layers with small thicknesses
use_submodel_correction = False
submodel_margin = 1  # Make the submodel simulation 1um larger than the corrected region bounding box

# Prepare output directory
dir_path = create_or_empty_tmp_directory(Path(__file__).stem + "_output")

sim_box = pya.DBox(pya.DPoint(0, 0), pya.DPoint(2000, 2000))

# Simulation parameters
SimClass = get_single_element_sim_class(
    DoublePads, partition_region_function=partition_regions, ignore_ports=["port_drive"], center=sim_box.center()
)

sim_parameters = {
    "use_internal_ports": True,
    "use_ports": True,
    "name": "double_pads",
    "box": sim_box,
    "face_stack": ["1t1"],
    "metal_height": 0.2,
    "coupler_a": 5,
    "a": 5,
    "b": 20,
    "island1_taper_junction_width": 8.0,
    "island2_taper_junction_width": 8.0,
    "island1_taper_width": 8.0,
    "island2_taper_width": 8.0,
    "detach_tls_sheets_from_body": use_ansys,
    "tls_sheet_approximation": True,
    "tls_layer_thickness": [0.0048, 0.0003, 0.0024],
}

# Get layout
logging.basicConfig(level=logging.WARN, stream=sys.stdout)
layout = get_active_or_new_layout()
layout.dbu = 1e-4

simulation = SimClass(layout, **sim_parameters)

bulk_corrections = None
submodel_simulations = []

if use_ansys:
    solution = AnsysEigenmodeSolution(
        max_delta_f=0.05,
        n_modes=1,
        min_frequency=1.0,
        maximum_passes=20,
        integrate_energies=True,
    )
else:
    solution = ElmerEPR3DSolution(
        # Set opposite voltages [1, -1] on the islands and smaller voltage 0.1 on coupler
        voltage_excitations=[1, 0.1, -1],
        mesh_size=refine_metal_edges(5.0, 0.5),
        save_elmer_data=use_submodel_correction,
        p_element_order=2,
    )
    if use_submodel_correction:
        bulk_corrections = "leadsbulk"

        submodel_params = {
            # Disable warnings
            "use_ports": False,
            "small_shape_area": 0.01,
            # 3D TLS layers
            "tls_sheet_approximation": False,
            "tls_layer_material": ["oxideMA", "oxideMS", "oxideSA"],
            "material_dict": {
                **simulation.get_material_dict(),
                "oxideMA": {"permittivity": 8},
                "oxideMS": {"permittivity": 11.4},
                "oxideSA": {"permittivity": 4},
            },
        }
        # Submodel centered at the junction
        # When used as EPR correction, the partition region should be fully contained within the submodel domain
        leads_part_reg = next(p for p in simulation.get_partition_regions() if p.name == bulk_corrections)
        print("NOTE: Empty partition region warnings are expected when initializing the submodel", flush=True)
        # Name needs to correspond to the partition region name we are correcting
        submodel_name = sim_parameters["name"] + "_" + bulk_corrections
        junction_sim = SimClass(
            layout,
            **{
                **sim_parameters,
                **submodel_params,
                "name": submodel_name,
                "box": leads_part_reg.region.bbox().to_dtype(dbu=simulation.layout.dbu).enlarge(submodel_margin),
                "substrate_height": leads_part_reg.vertical_dimensions + submodel_margin,
                "upper_box_height": leads_part_reg.vertical_dimensions + submodel_margin,
                "parent_simulation": simulation,
            },
        )
        # Updated solutions with finer meshing
        submodel_solution = solution.updated(
            mesh_size={**refine_metal_edges(0.05, 0.7), "*layerMA*": 1, "*layerMS*": 1, "*layerSA*": 1},
            # mesh_optimizer=None, # Optimizer doesn't like the thin interfaces
            linear_system_preconditioning="ILU3",  # For better convergence
        )
        submodel_simulations.append((junction_sim, submodel_solution))

# Tuples of Simulation and Solution instances
simulations = [(simulation, solution)]

# produce 2D EPR correction simulations
correction_simulations, post_process = get_epr_correction_simulations(
    simulations, correction_cuts, metal_height=0.2, bulk_corrections=bulk_corrections
)

simulations = simulations + submodel_simulations

# Export simulation files
if use_ansys:
    export_ansys(
        simulations,
        path=dir_path,
        exit_after_run=True,
        post_process=PostProcess("epr", command=None, folder=""),
    )
else:  # use Elmer
    export_elmer(
        simulations,
        path=dir_path,
        workflow={"elmer_n_processes": -1, "gmsh_n_threads": -1},
        post_process=PostProcess("epr", command=None, folder=""),
    )

export_elmer(
    correction_simulations,
    dir_path,
    file_prefix="epr",
    post_process=post_process,
)

# Write and open oas file
open_with_klayout_or_default_application(export_simulation_oas(simulations, dir_path))
open_with_klayout_or_default_application(export_simulation_oas(correction_simulations, dir_path, "epr"))
