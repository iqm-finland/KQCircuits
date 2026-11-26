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
import json
import warnings
from dataclasses import dataclass, asdict, field, replace
from pathlib import Path

DEFAULT_FILE_PREFIX = "simulation"


def workflow_filename(file_prefix: str = DEFAULT_FILE_PREFIX) -> str:
    """Returns the name of the workflow file of an export with the given ``file_prefix``.

    The default prefix gives ``workflow.json``, others ``<file_prefix>_workflow.json``, so that multiple exports
    into the same folder do not overwrite each others workflows."""
    return "workflow.json" if file_prefix == DEFAULT_FILE_PREFIX else f"{file_prefix}_workflow.json"


@dataclass(kw_only=True, frozen=True)
class ElmerWorkflow:
    """Parameters controlling how an exported Elmer simulation is run.

    Instances are immutable; use :meth:`updated` to get a modified copy. Unknown parameter names raise a
    ``TypeError`` on construction.

    Args:
        run_gmsh: Run Gmsh to create the mesh.
        run_gmsh_gui: Show the mesh in the Gmsh GUI after it is created. For large meshes this can take a long time.
        run_elmergrid: Run ElmerGrid to convert the mesh to the format supported by Elmer.
        write_elmer_sifs: Write the Elmer sif files.
        run_elmer: Run ElmerSolver.
        run_paraview: Create the visual view of the results. Can be disabled to speed up the process.
        run_paraview_gui: Open the ParaView GUI. If False, pvbatch only creates screenshots. Set to False
            automatically when the export script is run with ``-q``.
        run_klayout_gui: Open the exported simulation geometries in the KLayout GUI.
        python_executable: Python executable used in the generated scripts. For example the symbolic link ``kqclib``
            when using the singularity image, or a full path.
        n_workers: Number of parallel independent simulations. Values larger than 1 activate the simple workload
            manager. -1 uses as many as there are available CPUs.
        elmer_n_processes: Number of MPI processes per simulation. -1 uses as many as there are available CPUs.
        elmer_n_threads: Number of OpenMP threads per Elmer process. -1 uses as many as there are available CPUs.
        gmsh_n_threads: Number of threads used by Gmsh. -1 uses as many as there are available CPUs.
        delete_meshes: Delete the mesh files after each simulation to reduce disk usage in long sweeps.
        sbatch_parameters: Slurm settings. If non-empty, the simulation is exported for Slurm and the resource
            settings (``n_workers``, ``elmer_n_processes``, ``gmsh_n_threads``, ...) are read from this dictionary
            instead of the corresponding parameters above. See the KQCircuits documentation page ``Gmsh/Elmer export``
            for the available keys.
        _parallelization_level: Set automatically on export. One of ``"full_simulation"``, ``"elmer"`` or ``"none"``.
        _n_simulations: Set automatically on export to the upper limit of useful parallel workers.
    """

    run_gmsh: bool = True
    run_gmsh_gui: bool = False
    run_elmergrid: bool = True
    write_elmer_sifs: bool = True
    run_elmer: bool = True
    run_paraview: bool = False
    run_paraview_gui: bool = True
    run_klayout_gui: bool = True

    python_executable: str = "python"

    n_workers: int = 1
    elmer_n_processes: int = 1
    elmer_n_threads: int = 1
    gmsh_n_threads: int = 1

    delete_meshes: bool = False

    sbatch_parameters: dict = field(default_factory=dict)

    _parallelization_level: str = "none"
    _n_simulations: int = 1

    @classmethod
    def from_any(cls, workflow):
        """Returns ``workflow`` as an ElmerWorkflow. ``None`` gives the defaults and a dictionary is converted
        with a deprecation warning.

        Args:
            workflow: Workflow object to be converted
        """
        if workflow is None:
            return cls()
        if isinstance(workflow, dict):
            warnings.warn(
                "Passing the workflow as a dictionary is deprecated, use ElmerWorkflow instead.",
                DeprecationWarning,
                stacklevel=3,
            )
            return cls(**workflow)
        return workflow

    def updated(self, **parameters):
        """Returns a modified copy of the ElmerWorkflow object"""
        return replace(self, **parameters)

    def to_dict(self):
        """Returns a dictionary representation of the ElmerWorkflow object, as stored in ``workflow.json``.

        Empty ``sbatch_parameters`` is left out, since the run scripts use its presence to detect Slurm usage.
        """
        data = asdict(self)
        if not data["sbatch_parameters"]:
            del data["sbatch_parameters"]
        return data

    def write(self, path: Path, file_prefix: str = DEFAULT_FILE_PREFIX) -> Path:
        """Writes the workflow to ``workflow.json`` (see :func:`workflow_filename`) in the folder ``path`` and returns
        the file path.

        The run scripts read the workflow from this file, so it can be edited manually after the export."""
        file_path = Path(path) / workflow_filename(file_prefix)
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=4)
        return file_path
