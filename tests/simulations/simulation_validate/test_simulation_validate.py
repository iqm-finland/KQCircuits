# This code is part of KQCircuits
# Copyright (C) 2024 IQM Finland Oy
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

import pytest
from kqcircuits.elements.waveguide_coplanar import WaveguideCoplanar
from kqcircuits.pya_resolver import pya
from kqcircuits.simulations.lumped_element import LumpedElement
from kqcircuits.simulations.simulation import Simulation
from kqcircuits.simulations.layered_simulation import LayeredSimulation
from kqcircuits.simulations.cross_section_simulation import CrossSectionSimulation
from kqcircuits.simulations.waveguides_sim import WaveGuidesSim
from kqcircuits.simulations.export.ansys.ansys_solution import (
    AnsysCurrentSolution,
    AnsysHfssSolution,
    AnsysEigenmodeSolution,
    AnsysVoltageSolution,
    AnsysQ3dSolution,
)
from kqcircuits.simulations.export.elmer.elmer_solution import (
    ElmerVectorHelmholtzSolution,
    ElmerCapacitanceSolution,
    ElmerCrossSectionSolution,
    ElmerEPR3DSolution,
)
from kqcircuits.simulations.export.simulation_validate import (
    ValidateSimError,
    has_no_ports_when_required,
    has_edgeport_when_forbidden,
    lumped_elements_with_supported_solution,
    flux_integration_layer_exists_if_needed,
    simulation_and_solution_types_match,
)


@pytest.mark.parametrize(
    "solution",
    [
        AnsysHfssSolution(),
        AnsysQ3dSolution(),
        AnsysEigenmodeSolution(),
        AnsysCurrentSolution(),
        AnsysVoltageSolution(),
        ElmerVectorHelmholtzSolution(),
        ElmerCapacitanceSolution(),
        ElmerEPR3DSolution(),
    ],
)
def test_simulation_and_solution_types_match(layout, solution):
    simulation_and_solution_types_match(LayeredSimulation(layout), solution)


@pytest.mark.parametrize("solution", [ElmerCrossSectionSolution()])
def test_cs_simulation_and_solution_types_match(layout, solution):
    simulation_and_solution_types_match(CrossSectionSimulation(layout), solution)


@pytest.mark.parametrize("solution", [ElmerCrossSectionSolution()])
def test_simulation_and_solution_types_mismatch(layout, solution):
    with pytest.raises(ValidateSimError) as expected_error:
        simulation_and_solution_types_match(LayeredSimulation(layout), solution)
    assert expected_error.value.validation_type == "simulation_and_solution_types_match"


@pytest.mark.parametrize(
    "solution",
    [
        AnsysHfssSolution(),
        AnsysQ3dSolution(),
        AnsysEigenmodeSolution(),
        AnsysCurrentSolution(),
        AnsysVoltageSolution(),
        ElmerVectorHelmholtzSolution(),
        ElmerCapacitanceSolution(),
        ElmerEPR3DSolution(),
    ],
)
def test_simulation_and_solution_types_mismatch(layout, solution):
    with pytest.raises(ValidateSimError) as expected_error:
        simulation_and_solution_types_match(CrossSectionSimulation(layout), solution)
    assert expected_error.value.validation_type == "simulation_and_solution_types_match"


@pytest.mark.parametrize(
    "solution",
    [
        AnsysCurrentSolution(),
        AnsysHfssSolution(),
        AnsysVoltageSolution(),
        ElmerVectorHelmholtzSolution(),
    ],
)
def test_has_no_ports_when_required(layout, solution):
    has_no_ports_when_required(WaveGuidesSim(layout, use_edge_ports=False), solution)


@pytest.mark.parametrize(
    "solution",
    [
        AnsysCurrentSolution(),
        AnsysHfssSolution(),
        AnsysVoltageSolution(),
        ElmerVectorHelmholtzSolution(),
    ],
)
def test_raise_no_port_error_when_required(layout, solution):
    with pytest.raises(ValidateSimError) as expected_error:
        has_no_ports_when_required(Simulation(layout), solution)
    assert expected_error.value.validation_type == "has_no_ports_when_required"


@pytest.mark.parametrize("solution", [AnsysEigenmodeSolution(), AnsysVoltageSolution(), AnsysCurrentSolution()])
def test_has_edgeport_when_forbidden(layout, solution):
    has_edgeport_when_forbidden(WaveGuidesSim(layout, use_edge_ports=False), solution)


@pytest.mark.parametrize("solution", [AnsysEigenmodeSolution(), AnsysVoltageSolution(), AnsysCurrentSolution()])
def test_raise_edgeport_error_when_forbidden(layout, solution):
    with pytest.raises(ValidateSimError) as expected_error:
        has_edgeport_when_forbidden(WaveGuidesSim(layout, port_termination_end=False), solution)
    assert expected_error.value.validation_type == "has_edgeport_when_forbidden"


@pytest.mark.parametrize(
    "solution", [AnsysHfssSolution(), AnsysEigenmodeSolution(), AnsysCurrentSolution(), AnsysVoltageSolution()]
)
def test_flux_integration_layer_exists_if_needed_passes_if_no_layers(layout, solution):
    flux_integration_layer_exists_if_needed(Simulation(layout), solution)


@pytest.mark.parametrize(
    "solution_cls", [AnsysHfssSolution, AnsysEigenmodeSolution, AnsysCurrentSolution, AnsysVoltageSolution]
)
def test_flux_integration_layer_exists_if_needed_passes_if_has_needed_layer(layout, solution_cls):
    flux_integration_layer_exists_if_needed(
        Simulation(layout, partition_regions=[{"z": 1.0}]), solution_cls(integrate_magnetic_flux=True)
    )


@pytest.mark.parametrize(
    "solution_cls", [AnsysHfssSolution, AnsysEigenmodeSolution, AnsysCurrentSolution, AnsysVoltageSolution]
)
def test_flux_integration_layer_passes_if_not_integrating_flux(layout, solution_cls):
    flux_integration_layer_exists_if_needed(Simulation(layout), solution_cls(integrate_magnetic_flux=False))


@pytest.mark.parametrize(
    "solution_cls", [AnsysHfssSolution, AnsysEigenmodeSolution, AnsysCurrentSolution, AnsysVoltageSolution]
)
def test_raise_flux_integration_error_if_has_no_needed_layer(layout, solution_cls):
    with pytest.raises(ValidateSimError) as expected_error:
        flux_integration_layer_exists_if_needed(Simulation(layout), solution_cls(integrate_magnetic_flux=True))
    assert expected_error.value.validation_type == "flux_integration_layer_exists_if_needed"


class _LumpedSim(Simulation):
    """A straight CPW with a shunt lumped element across its upper gap."""

    def build(self):
        y = self.box.center().y
        path = pya.DPath([pya.DPoint(self.box.left, y), pya.DPoint(self.box.right, y)], 0)
        self.insert_cell(WaveguideCoplanar, path=path, a=self.a, b=self.b)
        start, end = pya.DPoint(300, y + self.a / 2), pya.DPoint(300, y + self.a / 2 + self.b)
        self.lumped_elements.append(LumpedElement("Shunt", start, end, resistance=50))


@pytest.mark.parametrize(
    "solution",
    [
        AnsysHfssSolution(),
        AnsysEigenmodeSolution(),
        AnsysCurrentSolution(),
        AnsysVoltageSolution(),
        ElmerCapacitanceSolution(),
    ],
)
def test_lumped_elements_with_supported_solution(layout, solution):
    lumped_elements_with_supported_solution(_LumpedSim(layout), solution)


def test_q3d_without_lumped_elements_passes(layout):
    lumped_elements_with_supported_solution(WaveGuidesSim(layout, use_edge_ports=False), AnsysQ3dSolution())


def test_raise_lumped_elements_error_with_q3d(layout):
    with pytest.raises(ValidateSimError) as expected_error:
        lumped_elements_with_supported_solution(_LumpedSim(layout), AnsysQ3dSolution())
    assert expected_error.value.validation_type == "lumped_elements_with_supported_solution"
