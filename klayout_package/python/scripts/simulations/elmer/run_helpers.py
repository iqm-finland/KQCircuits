# This code is part of KQCircuits
# Copyright (C) 2022 IQM Finland Oy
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
import shutil
import subprocess
import os
import sys
import platform
import json
import glob
from pathlib import Path
from typing import Any
from multiprocessing import Pool
import importlib.util
import gmsh

has_tqdm = importlib.util.find_spec("tqdm") is not None
if has_tqdm:
    from tqdm import tqdm


def write_simulation_machine_versions_file(path: Path) -> None:
    """
    Writes file SIMULATION_MACHINE_VERSIONS into given file path.
    """
    versions: dict[str, Any] = {}
    versions["platform"] = platform.platform()
    versions["python"] = sys.version_info

    elmer_versions_list = []
    with open(next(path.joinpath("log_files").glob("*Elmer.log")), encoding="utf-8") as f:
        elmer_log = f.readlines()
        elmer_versions_list = [line.replace("\n", "") for line in elmer_log if "ersion" in line]

    versions["gmsh"] = gmsh.__version__
    versions["elmer"] = elmer_versions_list

    mpi_command = "mpirun" if shutil.which("mpirun") is not None else "mpiexec"
    if shutil.which(mpi_command) is not None:
        if mpi_command == "mpiexec":
            output = subprocess.check_output([mpi_command])
        else:
            output = subprocess.check_output([mpi_command, "--version"])
        versions["mpi"] = output.decode("ascii").split("\n", maxsplit=1)[0]

    paraview_command = "paraview"
    if shutil.which(paraview_command) is not None:
        try:
            output = subprocess.check_output([paraview_command, "--version"])
            versions["paraview"] = output.decode("ascii").split("\n", maxsplit=1)[0]
        except subprocess.CalledProcessError:
            versions["paraview"] = "unknown_version"

    with open("SIMULATION_MACHINE_VERSIONS.json", "w", encoding="utf-8") as file:
        json.dump(versions, file)


def run_elmer_grid(msh_path: Path | str, n_processes: int, exec_path_override: Path | None = None) -> None:
    """Run ElmerGrid to process meshes from .msh format to Elmer's mesh format. Partitions mesh if n_processes > 1"""
    mesh_dir = Path(msh_path).stem
    mesh_exists_identifier = f"partitioning.{n_processes}" if n_processes > 1 else "mesh.elements"
    if Path(mesh_dir).joinpath(mesh_exists_identifier).exists():
        logging.info(f"Reusing existing mesh from {str(mesh_dir)}/")
        return
    elmergrid_executable = shutil.which("ElmerGrid")
    if elmergrid_executable is not None:
        subprocess.check_call([elmergrid_executable, "14", "2", msh_path], cwd=exec_path_override)
        if n_processes > 1:
            subprocess.check_call(
                [
                    elmergrid_executable,
                    "2",
                    "2",
                    mesh_dir + "/",
                    "-metis",
                    str(n_processes),
                    "4",
                    "-removeunused",
                ],
                cwd=exec_path_override,
            )
    else:
        logging.warning(
            "ElmerGrid was not found! Make sure you have ElmerFEM installed: https://github.com/ElmerCSC/elmerfem"
        )
        sys.exit()


def is_microsoft(exec_path_override: Path | str | None = None) -> bool:
    """Helper function to check if wsl is used"""
    # See if version file contains the string microsoft -> wsl
    run_cmd = ["grep", "-qi", "microsoft", "/proc/version"]
    ret = subprocess.call(run_cmd, cwd=exec_path_override)
    # subprocess returns 0 if substring is found, 1 if not and some other error code is the call fails
    if ret not in (0, 1):
        raise RuntimeError(f"Unexpected return code {ret} in is_microsoft() subprocess call")
    return not ret


def is_singularity(exec_path_override: Path | str | None = None) -> bool:
    """Helper function to check if Elmer is run with singularity
    NOTE This function only works when run OUTSIDE of singularity
    """
    # Follow the symbolic link pointing to ElmerSolver and check if path contains "singularity"
    run_cmd = ["readlink", "-f", "$(which", "ElmerSolver)", "|", "grep", "-qi", "singularity"]
    ret = subprocess.call(" ".join(run_cmd), shell=True, cwd=exec_path_override)
    # subprocess returns 0 if substring is found, 1 if not and some other error code is the call fails
    if ret not in (0, 1):
        raise RuntimeError(f"Unexpected return code {ret} is_singularity() subprocess call")
    return not ret


def worker(command: str, outfile: Path | str, cwd: Path | str, env: dict) -> int:
    """
    Worker for first level parallelization using Pool

    Args:
        command :       Command to be executed
        outfile :  If not None the output will be written to this file
        cwd     :  Working directory where the command will be executed
        env     :      Environment variables

    Returns:
        Exit code of the process
    """
    try:
        if outfile is not None:
            with open(outfile, "w", encoding="utf-8") as f:
                return subprocess.check_call(command, stdout=f, stderr=f, text=True, env=env, cwd=cwd)
        else:
            return subprocess.check_call(command, text=True, env=env, cwd=cwd)
    except subprocess.CalledProcessError as err:
        logging.warning(f"The worker for {err.cmd} exited with code {err.returncode}")
        logging.warning(err)
        return err.returncode


def pool_run_cmds(
    n_workers: int,
    cmds: list[list[str]],
    output_files: list | None = None,
    cwd: Path | str | None = None,
    env: dict | None = None,
) -> None:
    """
    Workload manager for running multiple commands (Elmer instances) in parallel

    Args:
        n_workers    :   Max number of parallel processes
        cmds         :  list of commands
        output_files :  list of output files, if none will print to stdout
        cwd          :  Working directory where the commands will be executed
                        (usually KQCircuits/tmp/sim_name)
        env          :  Environment variables

    """
    pool = Pool(n_workers)  # pylint: disable=consider-using-with

    if cwd is None:
        cwd = os.getcwd()
    if env is None:
        env = os.environ.copy()
    if has_tqdm:
        progress_bar = tqdm(total=len(cmds), unit="sim")

    def update_progress_bar(process):
        if has_tqdm:
            progress_bar.update()
        else:
            logging.info(f"{process.stdout} done!")

    if output_files is None:
        output_files = len(cmds) * [None]
    logging.info("Starting simulations:\n")
    for sim, f in zip(cmds, output_files):
        pool.apply_async(
            worker,
            (
                sim,
                f,
                cwd,
                env,
            ),
            callback=update_progress_bar,
        )

    pool.close()
    pool.join()


def elmer_check_warnings(log_file: Path | str, cwd: Path | str | None = None):
    """
    Reads the Elmer log file and propagates all warnings to python logging.warning

    Also logs a warning in case a linear system did not converge

    Args:
        log_file   : Relative path of the Elmer.log file (from cwd)
        cwd        : Working directory where the commands will be executed
    """
    if cwd is not None:
        log_file = Path(cwd).joinpath(log_file)

    log_file = Path(log_file).resolve()

    with open(log_file, "r", encoding="utf-8") as f:
        lines = [line.rstrip() for line in f]

    ignore_warnings = ["loadrestartfile: permutation vector too small:"]
    warnings = {}
    # Only log each warning once
    for ind, l in enumerate(lines, 1):
        warn_str = ""
        l_lower = l.lower()
        if "error" in l_lower:
            warn_str = l
        elif "warning" in l_lower and not any(w in l_lower for w in ignore_warnings):
            warn_str = l.replace("WARNING::", "")
        elif "did not converge" in l_lower:
            warn_str = "Linear system iteration did not converge"
        elif "solution trivially zero" in l_lower:
            warn_str = "Solution trivially zero"

        if warn_str:
            warnings[warn_str] = warnings.get(warn_str, []) + [str(ind)]

    if warnings:
        all_warnings = f"Elmer completed with warnings. Log file: {log_file}\n"
        for warning, lines in warnings.items():
            lines_str = ", ".join(lines) if len(lines) < 6 else ", ".join(lines[:5]) + f" (+ {len(lines) - 5} more)"
            all_warnings += f"{warning}. See lines: {lines_str}\n"
        # hack to prevent duplicating the warnings
        logger = logging.getLogger()
        old_handlers = logger.handlers
        logger.handlers = old_handlers[-1:]
        logging.warning(all_warnings)
        logger.handlers = old_handlers


def _run_elmer_solver(
    sim_name: str,
    sif_names: list[str],
    n_parallel_simulations: int,
    n_processes: int,
    n_threads: int,
    exec_path_override: Path | str | None = None,
) -> None:
    """
    Internal function for running ElmerSolver based on explicit variables instead of the json file

    Args:
        sim_name              : Simulation name e.g name of the folder with sif files
        sif_names             : Simulation sif names. These sifs need to already exist when calling this function
        n_parallel_simulations: Number of parallel simulations
        n_processes           : Number of dependent processes for each simulation
        n_threads             : Number of threads to be used with elmer
        exec_path_override    : Working directory where the commands will be executed
                                       (usually KQCircuits/tmp/sim_name)
    """

    my_env = os.environ.copy()
    my_env["OMP_NUM_THREADS"] = str(n_threads)

    elmersolver_executable = shutil.which("ElmerSolver")
    elmersolver_mpi_executable = shutil.which("ElmerSolver_mpi")

    sif_paths = [str(Path(sim_name).joinpath(f"{sif_file}.sif").as_posix()) for sif_file in sif_names]

    if n_processes > 1 and elmersolver_mpi_executable is not None:
        if sys.platform == "linux" and is_microsoft(exec_path_override) and is_singularity(exec_path_override):
            # If using wsl and singularity the mpi command needs to be given inside singularity
            run_cmds = [[elmersolver_mpi_executable, sif, "-np", str(n_processes)] for sif in sif_paths]
        else:
            mpi_command = "mpirun" if shutil.which("mpirun") is not None else "mpiexec"
            run_cmds = [[mpi_command, "-np", str(n_processes), elmersolver_mpi_executable, sif] for sif in sif_paths]

    elif elmersolver_executable is not None:
        run_cmds = [[elmersolver_executable, sif] for sif in sif_paths]
    else:
        logging.warning(
            "ElmerSolver was not found! Make sure you have ElmerFEM installed: https://github.com/ElmerCSC/elmerfem"
        )
        sys.exit()
    output_files = [f"log_files/{sif}.Elmer.log" for sif in sif_names]

    if n_parallel_simulations > 1:
        pool_run_cmds(n_parallel_simulations, run_cmds, output_files=output_files, cwd=exec_path_override, env=my_env)
    else:
        for cmd, out in zip(run_cmds, output_files):
            with open(out, "w", encoding="utf-8") as f:
                subprocess.check_call(cmd, cwd=exec_path_override, env=my_env, stdout=f)

    for outfile in output_files:
        elmer_check_warnings(outfile, cwd=exec_path_override)


def run_elmer_solver(json_data: dict[str, Any], exec_path_override: Path | str | None = None) -> None:
    """
    Runs Elmersolver for the sif files defined in json_data
    The meshes and .sif files must be already prepared and found in `exec_path_override` directory

    Args:
        json_data         : Simulation data loaded from the .json in simulation tmp folder
        exec_path_override: Working directory from where the simulations are run (usually KQCircuits/tmp/sim_name)

    """
    if json_data["workflow"]["_parallelization_level"] == "elmer":
        n_parallel_simulations = json_data["workflow"].get("n_workers", 1)
    else:
        n_parallel_simulations = 1

    n_processes = json_data["workflow"].get("elmer_n_processes", 1)
    n_threads = json_data["workflow"].get("elmer_n_threads", 1)

    _run_elmer_solver(
        sim_name=json_data["name"],
        sif_names=json_data["sif_names"],
        n_parallel_simulations=n_parallel_simulations,
        n_processes=n_processes,
        n_threads=n_threads,
        exec_path_override=exec_path_override,
    )


def run_paraview(
    result_path: Path | str,
    exec_path_override: Path | str | None = None,
    cross_section: bool = False,
    run_paraview_gui=False,
):
    """Open simulation results in paraview.

    Args:
        run_paraview_gui: if True, launches the ParaView GUI; if False, generates screenshots via pvbatch without a GUI.
    """

    result_path = Path(result_path)
    pvtu_files = glob.glob(f"{result_path}*.pvtu")
    vtu_files = glob.glob(f"{result_path}*.vtu")
    sif_files = glob.glob(f"{result_path}*.sif")
    data_files = pvtu_files if pvtu_files else vtu_files

    logging.info(
        f"run_paraview called: run_paraview_gui={run_paraview_gui}, "
        f"pvbatch={shutil.which('pvbatch')}, paraview={shutil.which('paraview')}"
    )

    if not run_paraview_gui:
        pvbatch_executable = shutil.which("pvbatch")
        if pvbatch_executable:
            logging.info(f"Using pvbatch for screenshot generation: {pvbatch_executable}")
            paraview_macro_path = repr(str(Path(Path(Path.cwd()) / "scripts/paraview_macro.py").parent))
            try:
                pv_script_path = f"{result_path.name}_pv.py"
                with open(pv_script_path, "w", encoding="utf-8") as f:
                    f.write(
                        f"import sys\n"
                        f"sys.path.insert(0, {paraview_macro_path})\n"
                        f"from paraview_macro import run_macro\n"
                        f"run_macro({data_files}, {sif_files}, {cross_section})\n"
                    )
                subprocess.check_call([pvbatch_executable] + [pv_script_path])
                logging.info("Screenshot generation completed successfully")
                return
            except (ValueError, NameError, TypeError, SyntaxError, subprocess.CalledProcessError) as e:
                logging.warning(f"Failed to generate screenshots using pvbatch: {e}")
                return
        else:
            logging.warning("pvbatch was not found. Screenshots will not be generated.")
            return

    paraview_executable = shutil.which("paraview")
    if paraview_executable:
        logging.info("Opening ParaView GUI")
        paraview_macro_path = repr(str(Path(Path(Path.cwd()) / "scripts/paraview_macro.py").parent))
        try:
            pv_script_path = f"{result_path.name}_pv.py"
            with open(pv_script_path, "w", encoding="utf-8") as f:
                f.write(
                    f"import sys\n"
                    f"sys.path.insert(0, {paraview_macro_path})\n"
                    f"from paraview_macro import run_macro\n"
                    f"run_macro({data_files}, {sif_files}, {cross_section})\n"
                )
            subprocess.check_call([paraview_executable] + data_files + [pv_script_path])
        except (ValueError, NameError, TypeError, SyntaxError, subprocess.CalledProcessError) as e:
            logging.warning(f"Paraview automated visualisation failed. Opening ParaView with data only. Error: {e}")
            subprocess.check_call([paraview_executable] + data_files, cwd=exec_path_override)
    else:
        logging.warning("Paraview was not found! Make sure you have it installed: https://www.paraview.org/")
