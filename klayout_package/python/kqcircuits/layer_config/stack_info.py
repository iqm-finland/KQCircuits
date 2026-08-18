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

import re


class FaceInfo:
    """FaceInfo class contains parameters specific to a particular face"""

    def __init__(self, face_id, face_id_across_vacuum, face_id_across_substrate, **face_info_params):
        self.face_id = face_id
        self.face_id_across_vacuum = face_id_across_vacuum
        self.face_id_across_substrate = face_id_across_substrate
        for k, v in face_info_params.items():
            if k not in ["a", "b"]:
                setattr(self, k, v)

    def __repr__(self) -> str:
        return (
            f"FaceInfo({repr(self.face_id)}, {repr(self.face_id_across_vacuum)}, {repr(self.face_id_across_substrate)})"
        )


class StackInfo:
    def __init__(self, face_infos, physical_order_face_ids, ml_stack=None):
        self.face_infos = face_infos
        self.face_infos_dict = {fi.face_id: fi for fi in face_infos}
        self.physical_order_face_ids = physical_order_face_ids
        # pylint: disable=R1718
        if set(physical_order_face_ids) != set([fi.face_id for fi in face_infos]):
            raise ValueError(
                "elements of physical_order_face_ids should match the face_id attributes in the set"
                " of FaceInfo objects"
            )
        self.ml_stack = ml_stack

    def __repr__(self) -> str:
        """Returns the string representation of the stack info."""
        stack = []
        for face_id in self.physical_order_face_ids:
            stack.append(face_id)
            face_info = self.face_infos_dict[face_id]
            across_vac = face_info.face_id_across_vacuum
            across_sub = face_info.face_id_across_substrate
            if across_sub and across_sub not in stack:
                stack.append("sub")
            elif across_vac and across_vac not in stack:
                stack.append("vac")
        return (
            f"Layers: {' - '.join(stack)}\n"
            f"StackInfo(\n"
            f"  physical_order_face_ids: {repr(self.physical_order_face_ids)},\n"
            f"  face_infos_dict: {repr(self.face_infos_dict)},\n"
            f"  ml_stack: {repr(self.ml_stack)}\n"
            f")"
        )

    def get_face_info(self, face_name):
        return self.face_infos_dict[face_name]

    def get_highest_face_id_on_tier(self, tier):
        return [x.face_id for x in self.face_infos if x.face_id[0] == str(tier)][-1]

    def get_lowest_face_id_on_tier(self, tier):
        return [x.face_id for x in self.face_infos if x.face_id[0] == str(tier)][0]

    def get_tiers(self):
        tiers = []
        seen = set()
        for face_id in self.physical_order_face_ids:
            if face_id[0] not in seen:
                tiers.append(face_id[0])
                seen.add(face_id[0])
        return tiers

    def get_opposing_face_ids(self):
        opposing_face_ids = []
        tiers = self.get_tiers()
        for tier in tiers[:-1]:
            t_face = self.get_highest_face_id_on_tier(tier)
            b_face = self.physical_order_face_ids[self.physical_order_face_ids.index(t_face) + 1]
            opposing_face_ids.append((t_face, b_face))
        return opposing_face_ids

    def get_tier(self, face_id):
        return re.split("t|b", face_id)[0]

    def get_face_above(self, face_ids, active_face):
        if face_ids[active_face] == self.physical_order_face_ids[-1]:
            raise ValueError(f"Current face_id {face_ids[active_face]} is the highest face")
        return face_ids.index(
            self.physical_order_face_ids[self.physical_order_face_ids.index(face_ids[active_face]) + 1]
        )

    def get_face_below(self, face_ids, active_face):
        if face_ids[active_face] == self.physical_order_face_ids[0]:
            raise ValueError(f"Current face_id {face_ids[active_face]} is the lowest face")
        return face_ids.index(
            self.physical_order_face_ids[self.physical_order_face_ids.index(face_ids[active_face]) - 1]
        )

    def face_id_x_vac(self, face_ids, active_face):
        return self.get_face_info(face_ids[active_face]).face_id_across_vacuum

    def face_x_vac(self, face_ids, active_face):
        return face_ids.index(self.face_id_x_vac(face_ids, active_face))

    def face_id_x_sub(self, face_ids, active_face):
        return self.get_face_info(face_ids[active_face]).face_id_across_substrate

    def face_x_sub(self, face_ids, active_face):
        return face_ids.index(self.face_id_x_sub(face_ids, active_face))
