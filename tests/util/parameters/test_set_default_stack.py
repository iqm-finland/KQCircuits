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
import pytest

from kqcircuits.elements.element import Element, set_default_stack


def test_do_not_set_default_stack():
    class Test(Element):
        pass

    t = Test()
    assert t.stack_name == "default_stack"
    # Note: for backward compatibility, by default Element uses the historical order of face_ids and active face 0
    assert t.face_ids == ["1t1", "2b1", "1b1", "2t1"]
    assert t.active_face == 0


def test_set_default_stack():
    @set_default_stack("default_stack", active_face=1)
    class Test(Element):
        pass

    t = Test()
    assert t.stack_name == "default_stack"
    assert t.face_ids == ["1b1", "1t1", "2b1", "2t1"]
    assert t.active_face == 1


def test_set_default_stack_by_face_id():
    @set_default_stack("default_stack", active_face_id="1t1")
    class Test(Element):
        pass

    t = Test()
    assert t.stack_name == "default_stack"
    assert t.face_ids == ["1b1", "1t1", "2b1", "2t1"]
    assert t.active_face == 1


def test_set_single_face_stack():
    @set_default_stack("single_face_stack", active_face_id="1t1")
    class Test(Element):
        pass

    t = Test()
    assert t.stack_name == "single_face_stack"
    assert t.face_ids == ["1t1"]
    assert t.active_face == 0


def test_try_to_set_nonexistent_stack():
    with pytest.raises(Exception):

        @set_default_stack("_non_existent_stack")
        class Test(Element):
            pass
