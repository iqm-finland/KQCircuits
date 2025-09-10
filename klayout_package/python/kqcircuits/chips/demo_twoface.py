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


from kqcircuits.chips.chip import Chip
from kqcircuits.elements.finger_capacitor_square import FingerCapacitorSquare
from kqcircuits.elements.finger_capacitor_taper import FingerCapacitorTaper
from kqcircuits.elements.meander import Meander
from kqcircuits.junctions.junction import Junction
from kqcircuits.qubits.swissmon import Swissmon
from kqcircuits.elements.waveguide_composite import WaveguideComposite
from kqcircuits.util.node import Node
from kqcircuits.elements.waveguide_coplanar_splitter import WaveguideCoplanarSplitter
from kqcircuits.pya_resolver import pya
from kqcircuits.util.geometry_helper import point_shift_along_vector
from kqcircuits.util.parameters import Param, pdt, add_parameters_from
from kqcircuits.chips.demo import Demo


@add_parameters_from(Demo, "readout_res_lengths", "include_couplers", frames_enabled=[0, 1])
@add_parameters_from(Junction, "junction_type")
class DemoTwoface(Chip):
    """Demonstration chip for 3D-integration (multi-face) features."""

    name_chip = Param(pdt.TypeString, "Name of the chip", "DT")

    def build(self):

        launcher_assignments = {
            # N
            2: "FL-QB1",
            3: "PL-1-IN",
            4: "PL-2-IN",
            5: "FL-QB2",
            # E
            7: "DL-QB2",
            12: "DL-QB4",
            # S
            14: "FL-QB4",
            15: "PL-2-OUT",
            16: "PL-1-OUT",
            17: "FL-QB3",
            # W
            19: "DL-QB3",
            24: "DL-QB1",
        }
        self.produce_launchers("ARD24", launcher_assignments)

        self.produce_qubits()
        if self.include_couplers:
            self.produce_couplers()
        self.produce_control_lines()
        self.produce_readout_structures()
        self.produce_probelines()

    def produce_qubits(self):
        dist_x = 2000  # distance from bottom chip edge
        dist_y = 3200
        self.produce_qubit(pya.DTrans(0, True, dist_x, 1e4 - dist_y), "QB1")
        self.produce_qubit(pya.DTrans(2, False, 1e4 - dist_x, 1e4 - dist_y), "QB2")
        self.produce_qubit(pya.DTrans(0, False, dist_x, dist_y), "QB3")
        self.produce_qubit(pya.DTrans(2, True, 1e4 - dist_x, dist_y), "QB4")

    def produce_qubit(self, trans, inst_name):
        self.insert_cell(
            Swissmon,
            trans,
            inst_name,
            cpl_length=[120, 120, 120],
            port_width=[4, 10, 4],
        )

    def produce_couplers(self):
        self.produce_coupler(1, 2)
        self.produce_coupler(4, 3)

    def produce_coupler(self, qubit_a_nr, qubit_b_nr):
        self.insert_cell(
            WaveguideComposite,
            nodes=[
                Node(self.refpoints[f"QB{qubit_a_nr}_port_cplr2"]),
                Node(self.refpoints[f"QB{qubit_b_nr}_port_cplr2"]),
            ],
            a=4,
            b=9,
        )

    def produce_control_lines(self):
        for qubit_nr in [1, 2, 3, 4]:
            self.produce_driveline(qubit_nr)
            self.produce_fluxline(qubit_nr)

    def produce_driveline(self, qubit_nr):
        port_drive = self.refpoints[f"QB{qubit_nr}_port_drive"]
        port_corner = self.refpoints[f"DL-QB{qubit_nr}_port_corner"]
        self.insert_cell(
            WaveguideComposite,
            nodes=[
                Node(self.refpoints[f"DL-QB{qubit_nr}_base"]),
                Node(port_corner),
                Node(port_drive),
            ],
            term2=self.b,
        )

    def produce_fluxline(self, qubit_nr):
        port_corner = self.refpoints[f"FL-QB{qubit_nr}_port_corner"]
        port_flux = self.refpoints[f"QB{qubit_nr}_port_flux"]
        shift = 1500 if qubit_nr in [3, 4] else -1500
        self.insert_cell(
            WaveguideComposite,
            nodes=[
                Node(self.refpoints[f"FL-QB{qubit_nr}_base"]),
                Node(port_corner + pya.DPoint(0, shift)),
                Node((port_flux.x, port_corner.y + shift)),
                Node(self.refpoints[f"QB{qubit_nr}_port_flux"]),
            ],
        )

    def produce_readout_structures(self):
        self.produce_readout_structure(1, False, 7)
        self.produce_readout_structure(2, True, 6)
        self.produce_readout_structure(3, False, 5)
        self.produce_readout_structure(4, True, 4)

    def produce_readout_structure(self, qubit_nr, mirrored, cap_finger_nr):

        # non-meandering part of the resonator

        point_1 = self.refpoints[f"QB{qubit_nr}_port_cplr1"]
        point_2 = point_shift_along_vector(
            self.refpoints[f"QB{qubit_nr}_port_cplr1"], self.refpoints[f"QB{qubit_nr}_base"], -700
        )
        point_3 = point_2 + pya.DPoint(-400 if mirrored else 400, 0)
        point_4 = point_3 + pya.DPoint(-100 if mirrored else 100, 0)

        face_across_vacuum = self.stack.face_x_vac(self.face_ids, self.active_face)
        face_id_across_vacuum = self.stack.face_id_x_vac(self.face_ids, self.active_face)

        waveguide_inst, _ = self.insert_cell(
            WaveguideComposite,
            nodes=[
                Node(point_1),
                Node(point_2),
                Node(point_3, face_id=face_id_across_vacuum),
                Node(point_4),
            ],
        )
        length_nonmeander = waveguide_inst.cell.length()

        # meandering part of the resonator

        meander_start = point_4
        meander_end = point_4 + pya.DPoint(-1300 if mirrored else 1300, 0)

        self.insert_cell(
            Meander,
            start_point=meander_start,
            end_point=meander_end,
            length=float(self.readout_res_lengths[qubit_nr - 1]) - length_nonmeander,
            meanders=5,
            active_face=face_across_vacuum,
        )

        # capacitor and tcross waveguide connecting resonator to probeline

        if mirrored:
            cap_rot = 2
            tcross_rot = 1
        else:
            cap_rot = 0
            tcross_rot = 3
        cap_cell = self.add_element(FingerCapacitorSquare, finger_number=cap_finger_nr, active_face=face_across_vacuum)
        cap_ref_rel = self.get_refpoints(cap_cell, pya.DTrans(cap_rot, False, 0, 0))
        cap_trans = pya.DTrans(cap_rot, False, meander_end + cap_ref_rel["base"] - cap_ref_rel["port_a"])
        _, cap_ref_abs = self.insert_cell(cap_cell, cap_trans)

        half_wg = self.a / 2 + self.b
        tcross_cell = self.add_element(
            WaveguideCoplanarSplitter,
            lengths=[half_wg, half_wg, half_wg + 30],
            port_names=["right", "left", "bottom"],
            active_face=face_across_vacuum,
        )
        tcross_ref_rel = self.get_refpoints(tcross_cell, pya.DTrans(tcross_rot, False, 0, 0))
        tcross_trans = pya.DTrans(tcross_rot, False, cap_ref_abs["port_b"] - tcross_ref_rel["port_bottom"])
        self.insert_cell(tcross_cell, tcross_trans, inst_name=f"PL{qubit_nr}", label_trans=pya.DCplxTrans(0.2))

    def produce_probelines(self):
        self.produce_probeline("PL-1", 1, 3, True, 4)
        self.produce_probeline("PL-2", 2, 4, False, 6)

    def produce_probeline(self, probeline_name, qubit_a_nr, qubit_b_nr, mirrored, cap_finger_nr):

        face_across_vacuum = self.stack.face_x_vac(self.face_ids, self.active_face)
        face_id_across_vacuum = self.stack.face_id_x_vac(self.face_ids, self.active_face)

        cap_cell = self.add_element(
            FingerCapacitorTaper, finger_number=cap_finger_nr, taper_length=20, active_face=face_across_vacuum
        )
        cap_trans = pya.DTrans(3, False, self.refpoints[f"PL{qubit_a_nr}_port_left"] + pya.DPoint(0, 700))
        _, cap_ref_abs = self.insert_cell(cap_cell, cap_trans)

        # segment 1
        self.insert_cell(
            WaveguideComposite,
            nodes=[
                Node(self.refpoints[f"{probeline_name}-IN_base"]),
                Node(self.refpoints[f"{probeline_name}-IN_port_corner"] + pya.DPoint(0, -1000)),
                Node(
                    (
                        self.refpoints[f"PL{qubit_a_nr}_port_left"].x,
                        self.refpoints[f"{probeline_name}-IN_port_corner"].y - 1000,
                    )
                ),
                Node(cap_ref_abs["port_a"] + pya.DPoint(0, 700), face_id=face_id_across_vacuum),
                Node(cap_ref_abs["port_a"]),
            ],
        )

        port_1_side = "left" if mirrored else "right"
        port_2_side = "right" if mirrored else "left"

        # segment 2
        self.insert_cell(
            WaveguideComposite,
            nodes=[
                Node(cap_ref_abs["port_b"]),
                Node(self.refpoints[f"PL{qubit_a_nr}_port_{port_1_side}"]),
            ],
            active_face=face_across_vacuum,
        )

        # segment 3
        self.insert_cell(
            WaveguideComposite,
            nodes=[
                Node(self.refpoints[f"PL{qubit_a_nr}_port_{port_2_side}"]),
                Node(self.refpoints[f"PL{qubit_b_nr}_port_{port_1_side}"]),
            ],
            active_face=face_across_vacuum,
        )

        # segment 4
        self.insert_cell(
            WaveguideComposite,
            nodes=[
                Node(self.refpoints[f"{probeline_name}-OUT_base"]),
                Node(self.refpoints[f"{probeline_name}-OUT_port_corner"] + pya.DPoint(0, 1000)),
                Node(
                    (
                        self.refpoints[f"PL{qubit_b_nr}_port_right"].x,
                        self.refpoints[f"{probeline_name}-OUT_port_corner"].y + 1000,
                    )
                ),
                Node(
                    self.refpoints[f"PL{qubit_b_nr}_port_right"] + pya.DPoint(0, -1400),
                    face_id=face_id_across_vacuum,
                ),
                Node(self.refpoints[f"PL{qubit_b_nr}_port_{port_2_side}"]),
            ],
        )
