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
import pytest
from kqcircuits.simulations.export.elmer.workflow import ElmerWorkflow, workflow_filename


def test_to_dict_omits_empty_sbatch_parameters():
    assert "sbatch_parameters" not in ElmerWorkflow().to_dict()
    assert ElmerWorkflow(sbatch_parameters={"n_workers": 2}).to_dict()["sbatch_parameters"] == {"n_workers": 2}


def test_from_any():
    assert ElmerWorkflow.from_any(None) == ElmerWorkflow()
    with pytest.warns(DeprecationWarning):
        assert ElmerWorkflow.from_any({"run_elmer": False}) == ElmerWorkflow(run_elmer=False)


def test_write_creates_workflow_json(tmp_path):
    workflow = ElmerWorkflow(n_workers=2, run_elmer=False)
    file_path = workflow.write(tmp_path)
    assert file_path == tmp_path / "workflow.json"
    assert json.loads(file_path.read_text()) == workflow.to_dict()


def test_workflow_filename_depends_on_file_prefix(tmp_path):
    assert workflow_filename() == "workflow.json"
    assert workflow_filename("epr") == "epr_workflow.json"
    assert ElmerWorkflow().write(tmp_path, "epr") == tmp_path / "epr_workflow.json"
