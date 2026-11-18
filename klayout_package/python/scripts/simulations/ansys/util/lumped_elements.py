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

"""Creates Lumped RLC boundaries from the ``lumped_elements`` entry of a KQCircuits simulation json.

Runs inside Ansys Electronics Desktop. Kept IronPython 2.7 compatible (no f-strings, no type hints).
"""

# pylint: disable=consider-using-f-string
SUPPORTED_ANSYS_TOOLS = ("hfss", "eigenmode", "current", "voltage")

# json key (SI value), AEDT "use" flag, AEDT value key, AEDT unit, scale from SI to that unit.
# Prefixed units on purpose: AEDT does not recognise a bare "F" for capacitance.
_COMPONENTS = (
    ("resistance", "UseResist:=", "Resistance:=", "ohm", 1.0),
    ("inductance", "UseInduct:=", "Inductance:=", "nH", 1e9),
    ("capacitance", "UseCap:=", "Capacitance:=", "fF", 1e15),
)


def _quantity(value, unit):
    return "%.16g%s" % (value, unit)


def _create_sheet(oEditor, name, points, units):
    """Creates a closed, covered polyline (= a 2D sheet) through the given 3D points."""
    closed = list(points) + [points[0]]
    oEditor.CreatePolyline(
        [
            "NAME:PolylineParameters",
            "IsPolylineCovered:=",
            True,
            "IsPolylineClosed:=",
            True,
            ["NAME:PolylinePoints"]
            + [
                [
                    "NAME:PLPoint",
                    "X:=",
                    _quantity(p[0], units),
                    "Y:=",
                    _quantity(p[1], units),
                    "Z:=",
                    _quantity(p[2], units),
                ]
                for p in closed
            ],
            ["NAME:PolylineSegments"]
            + [
                ["NAME:PLSegment", "SegmentType:=", "Line", "StartIndex:=", i, "NoOfPoints:=", 2]
                for i in range(len(points))
            ],
            [
                "NAME:PolylineXSection",
                "XSectionType:=",
                "None",
                "XSectionOrient:=",
                "Auto",
                "XSectionWidth:=",
                "0" + units,
                "XSectionTopWidth:=",
                "0" + units,
                "XSectionHeight:=",
                "0" + units,
                "XSectionNumSegments:=",
                "0",
                "XSectionBendType:=",
                "Corner",
            ],
        ],
        [
            "NAME:Attributes",
            "Name:=",
            name,
            "Flags:=",
            "",
            "Color:=",
            "(255 128 0)",
            "Transparency:=",
            0.3,
            "PartCoordinateSystem:=",
            "Global",
            "UDMId:=",
            "",
            "MaterialValue:=",
            '"vacuum"',
            "SurfaceMaterialValue:=",
            '""',
            "SolveInside:=",
            True,
            "IsMaterialEditable:=",
            True,
            "UseMaterialAppearance:=",
            False,
            "IsLightweight:=",
            False,
        ],
    )


def create_lumped_elements(oEditor, oBoundarySetup, data, oDesktop=None):
    """Creates one sheet + Lumped RLC boundary per entry in ``data["lumped_elements"]``.

    For element ``X`` this creates the sheet ``RLC_X`` and the boundary ``LumpRLC_X``, with the R, L, C values written
    directly into the boundary. Returns the names of the created sheets.
    """
    elements = data.get("lumped_elements") or []
    if not elements:
        return []

    ansys_tool = data.get("ansys_tool", "hfss")
    if ansys_tool not in SUPPORTED_ANSYS_TOOLS:
        if oDesktop is not None:
            oDesktop.AddMessage("", "", 1, "Lumped RLC elements are ignored with ansys_tool '%s'." % ansys_tool)
        return []

    units = data.get("units", "um")
    sheets = []
    for element in elements:
        name = element["name"]
        sheet = "RLC_%s" % name
        _create_sheet(oEditor, sheet, element["polygon"], units)

        arguments = [
            "NAME:LumpRLC_%s" % name,
            "Objects:=",
            [sheet],
            [
                "NAME:CurrentLine",
                "Coordinate System:=",
                "Global",
                "Start:=",
                [_quantity(c, units) for c in element["current_start"]],
                "End:=",
                [_quantity(c, units) for c in element["current_end"]],
            ],
            "RLC Type:=",
            element["rlc_type"],
        ]
        for key, use_flag, value_key, unit, scale in _COMPONENTS:
            value = element.get(key)
            if value is None:
                arguments += [use_flag, False]
            else:
                arguments += [use_flag, True, value_key, _quantity(value * scale, unit)]

        oBoundarySetup.AssignLumpedRLC(arguments)
        sheets.append(sheet)
    return sheets
