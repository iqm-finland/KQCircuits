# This code is part of KQCircuits
# Copyright (C) 2021 IQM Finland Oy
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


from kqcircuits.elements.flip_chip_connectors.flip_chip_connector import FlipChipConnector
from kqcircuits.util.geometry_helper import circle_polygon
from kqcircuits.util.parameters import Param, pdt


class FlipChipConnectorDc(FlipChipConnector):
    """PCell declaration for an inter-chip dc connector.

    .. MARKERS_FOR_PNG 0,0 0,15
    """

    one_sided_bump = Param(pdt.TypeBoolean, "Only add bump on active face", False)
    face_id_across_vacuum = Param(pdt.TypeString, "Face id of the face across from the active face", "")

    def build(self):
        ubm_shape = circle_polygon(self.ubm_diameter / 2, self.n)
        self.cell.shapes(self.get_layer("underbump_metallization", self.active_face)).insert(ubm_shape)

        avoidance_shape = circle_polygon(self.ubm_diameter / 2 + self.margin, self.n)
        self.cell.shapes(self.get_layer("ground_grid_avoidance", self.active_face)).insert(avoidance_shape)

        bump_shape = circle_polygon(self.bump_diameter / 2, self.n)
        self.cell.shapes(self.get_layer("indium_bump", self.active_face)).insert(bump_shape)  # bottom In bump
        if not self.one_sided_bump:
            if self.face_id_across_vacuum == "":
                self.face_id_across_vacuum = self.stack.get_face_info(
                    self.face_ids[self.active_face]
                ).face_id_across_vacuum
            face_across_vacuum = self.face_ids.index(self.face_id_across_vacuum)
            self.cell.shapes(self.get_layer("underbump_metallization", face_across_vacuum)).insert(ubm_shape)
            self.cell.shapes(self.get_layer("ground_grid_avoidance", face_across_vacuum)).insert(avoidance_shape)
            self.cell.shapes(self.get_layer("indium_bump", face_across_vacuum)).insert(bump_shape)  # top In bump
