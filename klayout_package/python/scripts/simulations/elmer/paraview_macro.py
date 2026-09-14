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

# This file contains a .py "macro" that runs from within ParaView.
# Note. The file uses dependencies that are NOT KQCircuits dependencies because it runs from within ParaView.
# If you use VSCode, you can disable python analysis warnings by adding the following to your `.vscode/settings.json`:
#   ```
#   { "python.analysis.ignore": [ "**/paraview_macro.py"] }
#   ```

import logging
import re
import json
from pathlib import Path
import paraview.simple as pv


def format_data(data_files: list[str], vtu_pvtu: str, cross_section: bool, render_view: object):
    """Formats the foundational data layers."""

    for i, data_file in enumerate(data_files):
        registration_name = Path(data_file).name
        parent = pv.FindSource(registration_name)

        if parent is None:
            xml_reader = pv.XMLPartitionedUnstructuredGridReader if vtu_pvtu == "pvtu" else pv.XMLUnstructuredGridReader
            parent = xml_reader(FileName=[data_file])

        if vtu_pvtu == "pvtu":
            parent.TimeArray = "None"

        display = pv.Show(parent, render_view, "UnstructuredGridRepresentation")
        display.Representation = "Surface"
        display.EdgeColor = (1.0, 1.0, 0.0)
        display.Opacity = 1

        if vtu_pvtu == "vtu":
            pv.ColorBy(display, ("POINTS", "potential"))
        display.SetScalarBarVisibility(render_view, True)

        if i + 1 < len(data_files) or not cross_section:
            pv.Hide(parent, render_view)


def get_thresholds(sif_files: list[str]) -> list[int]:
    """Determines lower and upper thresholds using .sif file."""

    if sif_files:
        try:
            sif_file_path = Path(Path(Path.cwd()) / sif_files[0])
            with open(sif_file_path, "r", encoding="utf-8") as f:
                sif_contents = f.read()
            pattern = r"(?<=Body\s)(\d*\n*)(.*\s){0,4}Target\sBodies\(\d*\).*(?=substrate_1.*\n)"
            matches = re.findall(pattern, sif_contents)
            thresholds = [int(matches[0][0]), int(matches[0][0]) + len(matches) - 1]
        except (ValueError, NameError, TypeError, FileNotFoundError):
            thresholds = []
        return thresholds
    return None


def apply_thresholds(data_files: list[str], vtu_pvtu: str, thresholds: list[int], render_view: object):
    """Formats thresholds with information from get_thresholds."""

    if not thresholds:
        return

    for i, data_file in enumerate(data_files):
        registration_name = Path(data_file).name
        parent = pv.FindSource(registration_name)
        threshold = pv.Threshold(registrationName=f"{registration_name}-threshold", Input=parent)
        threshold.ThresholdMethod = "Between"
        threshold.LowerThreshold = thresholds[0]
        threshold.UpperThreshold = thresholds[1]
        threshold.Scalars = ["CELLS", "GeometryIds"]
        threshold_display = pv.Show(threshold, render_view, "UnstructuredGridRepresentation")
        threshold_display.Representation = "Surface"
        if vtu_pvtu == "vtu":
            pv.ColorBy(threshold_display, ("POINTS", "potential"))
        threshold_display.SetScalarBarVisibility(render_view, True)

        if i + 1 < len(data_files):
            pv.Hide(threshold, render_view)


def render_data(simulation_folder_path: str, simulation_name: str, cross_section: bool, render_view: object):

    layout = pv.GetLayout()
    layout.SetSize(720, 650)

    new_box = []
    if simulation_name:
        try:
            path_to_simulation_json = f"{simulation_folder_path}/{simulation_name}.json"
            with open(path_to_simulation_json, "r", encoding="utf-8") as f:
                data = json.load(f)
            current_box = pv.GetActiveSource().GetDataInformation().GetBounds()
            try:
                new_box = {
                    "x_min": data["box"]["p1"]["x"] / 1e6,
                    "y_min": data["box"]["p1"]["y"] / 1e6,
                    "x_max": data["box"]["p2"]["x"] / 1e6,
                    "y_max": data["box"]["p2"]["y"] / 1e6,
                    "z_min": current_box[4],
                    "z_max": current_box[5],
                }
            except KeyError:
                new_box = {
                    "x_min": data["parameters"]["source_box"]["p1"]["x"] / 1e6,
                    "y_min": data["parameters"]["source_box"]["p1"]["y"] / 1e6,
                    "x_max": data["parameters"]["source_box"]["p2"]["x"] / 1e6,
                    "y_max": data["parameters"]["source_box"]["p2"]["y"] / 1e6,
                    "z_min": current_box[4],
                    "z_max": current_box[5],
                }
        except (FileNotFoundError, ValueError, KeyError):
            logging.warning("Failed to zoom automatically. Not a critical error.")

    render_view.ResetActiveCameraToNegativeZ()
    if new_box:
        if not cross_section:
            render_view.ResetCamera(
                new_box["x_min"],
                new_box["x_max"],
                new_box["y_min"],
                new_box["y_max"],
                new_box["z_min"],
                new_box["z_max"],
                True,
                0.9,
            )
        else:
            render_view.ResetCamera(True, 0.8)
            render_view.ResetCamera(True, (new_box["y_max"] / new_box["x_max"]) / 2)
            render_view.CameraFocalPoint = [3 * new_box["x_max"], 0, 0]
    else:
        render_view.ResetCamera(True, 0.9)


def run_macro(data_files: list[str], sif_files: list[str], cross_section: bool):
    """Calls other functions to run applicable parts of a ParaView visualisation."""

    if not data_files:
        raise FileNotFoundError("Error with ParaView automation. No data files passed to macro.")

    pv._DisableFirstRenderCameraReset()
    render_view = pv.GetActiveViewOrCreate("RenderView")

    simulation_folder_path = str(Path.cwd())
    simulation_name = Path(data_files[0]).parent
    vtu_pvtu = "pvtu" if ".pvtu" in data_files[0] else "vtu"
    format_data(data_files, vtu_pvtu, cross_section, render_view)

    if not cross_section:
        thresholds = get_thresholds(sif_files)
        apply_thresholds(data_files, vtu_pvtu, thresholds, render_view)
    render_data(simulation_folder_path, simulation_name, cross_section, render_view)

    pv.Render()
    pv.SaveScreenshot(f"{simulation_name}_potential.png", render_view, ImageResolution=[2560, 2560])
