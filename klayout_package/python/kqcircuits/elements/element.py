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
from inspect import isclass
import math
import logging

from kqcircuits.defaults import default_layers, default_faces, stacks, default_port_layers
from kqcircuits.layer_config.stack_info import StackInfo
from kqcircuits.pya_resolver import pya, lay, is_standalone_session
from kqcircuits.simulations.epr.gui_config import epr_gui_visualised_partition_regions
from kqcircuits.util.geometry_helper import get_cell_path_length
from kqcircuits.util.gui_epr_preview import draw_epr_markers
from kqcircuits.util.library_helper import load_libraries, to_library_name, to_module_name
from kqcircuits.util.parameters import Param, pdt, add_parameters_from
from kqcircuits.util.refpoints import Refpoints, WaveguideToSimPort


def get_refpoints(layer, cell, cell_transf=pya.DTrans(), rec_levels=None):
    """Returns Refpoints object for extracting reference points from given layer and cell.

    Args:
        layer: layer specification for source of refpoints
        cell: cell containing the refpoints
        cell_transf: transform for converting refpoints into target coordinate system
        rec_levels: recursion level when looking for refpoints from subcells. Set to 0 to disable recursion.

    Returns:
        Refpoints object, which behaves like dictionary, where keys are refpoints names, values are DPoints.

    """
    return Refpoints(layer, cell, cell_transf, rec_levels)


def get_all_ports(layout, cell, rec_levels=0, port_layer_list=None):
    """Returns all text elements defined in port_layer_list. If port_layer_list is None then use default_port_layers

    Args:
        layout: The layout that contains the layers in port_layer_list
        cell: cell containing the text elements
        rec_levels: recursion level when looking for text elements from subcells. Set to 0 to disable recursion.
        port_layer_list: list of the layers to search in

    Returns:
        Dictionary of all text elements defined in port_layer_list, their position and properties

    """
    all_ports = {}
    if port_layer_list is None:
        port_layer_dict = {layer_name: default_layers[layer_name] for layer_name in default_port_layers}
    else:
        port_layer_dict = {layer_name: default_layers[layer_name] for layer_name in port_layer_list}
    for layer_name, layer in port_layer_dict.items():
        shapes_iter = pya.RecursiveShapeIterator(cell.layout(), cell, layout.layer(layer))
        if rec_levels is not None:
            shapes_iter.max_depth = rec_levels
        while not shapes_iter.at_end():
            shape = shapes_iter.shape()
            if shape.is_text():
                all_ports[shape.dtext.string] = {
                    "pos": pya.DPoint(shape.dtext.x, shape.dtext.y),
                    "properties": shape.properties() if hasattr(shape, "properties") else {},
                }
            shapes_iter.next()
    return all_ports


def insert_cell_into(
    target_cell,
    cell,
    trans=None,
    inst_name=None,
    label_trans=None,
    align_to=None,
    align=None,
    rec_levels=0,
    **parameters,
):
    """Inserts a subcell into a given target cell.

    Note: This general method is useful to insert cells or elements into a static cell. To insert cells into an
    ``Element``, use the elements' ``insert_cell`` method, which has additional features such as parameter inheritance.

    It will use the given ``cell`` object or if ``cell`` is an Element class' name then directly
    take the provided keyword arguments to first create the cell object.

    If `inst_name` given, a label ``inst_name`` is added to labels layer at the ``base`` refpoint and `label_trans`
    transformation.

    Arguments:
        target_cell: Cell object to insert into
        cell: cell object or Element class name
        trans: used transformation for placement. None by default, which places the subcell into the coordinate
            origin of the parent cell. If `align` and `align_to` arguments are used, `trans` is applied to the
            `cell` before alignment transform which allows for example rotation of the `cell` before placement.
        inst_name: possible instance name inserted into subcell properties under `id`. Default is None
        label_trans: relative transformation for the instance name label
        align_to: ``DPoint`` or ``DVector`` location in parent cell coordinates for alignment of cell. Default is None
        align: name of the ``cell`` refpoint aligned to argument ``align_to``. Default is None
        rec_levels: recursion level when looking for refpoints from subcells. Set to 0 to disable recursion.
        **parameters: PCell parameters for the element, as keyword argument

    Return:
        tuple of placed cell instance and reference points with the same transformation
    """
    layout = target_cell.layout()
    if isclass(cell):
        cell = cell.create(layout, **parameters)

    if trans is None:
        trans = pya.DTrans()
    if (align_to and align) is not None:
        align = get_refpoints(layout.layer(default_layers["refpoints"]), cell, trans, rec_levels=rec_levels)[align]
        trans = pya.DCplxTrans(align_to - align) * trans

    cell_inst = target_cell.insert(pya.DCellInstArray(cell.cell_index(), trans))

    refpoints_abs = get_refpoints(layout.layer(default_layers["refpoints"]), cell, cell_inst.dcplx_trans, rec_levels)
    if inst_name is not None:
        cell_inst.set_property("id", inst_name)
        if label_trans is not None:
            label_trans_str = pya.DCplxTrans(label_trans).to_s()  # must be saved as string to avoid errors
            cell_inst.set_property("label_trans", label_trans_str)
    return cell_inst, refpoints_abs


def resolve_face(face_id, face_ids):
    """Returns face_id if the parameter is given as string or face_ids[face_id] otherwise.
    The face_id as a string must be a key in default_faces but does not necessarily need to be in face_ids.
    """
    return face_id if isinstance(face_id, str) else face_ids[face_id]


def parameter_order_key(key):
    """Sort criteria for PCell parameters.

    Push ``_epr_`` parameters to the bottom of the list, otherwise sort alphabetically.
    """
    param_name, _ = key
    if param_name.startswith("_epr_"):
        return (1,)
    return 0, param_name


def set_default_stack(stack_name: str, active_face: int = 0, active_face_id: str | None = None):
    """Shorthand decorator to set ``stack_name``, ``face_ids`` and ``active_face`` parameters.

    ``face_ids`` is taken from the phyiscal order of face ids in the stack definition. The active face can either be
    set by the integer index ``active_face``, or by the face id string ``active_face_id``. If neither are supplied, the
    lowest order face is used.

    Args:
        stack_name: the stack name in default_stacks to use by default for this element
        active_face: default active face index to use for this element. Defaults to 0.
        active_face_id: default active face id string to use. If supplied, ``active_face`` is ignored.
    """
    face_ids = stacks[stack_name].physical_order_face_ids
    if active_face_id is not None:
        active_face = face_ids.index(active_face_id)
    return add_parameters_from(Element, stack_name=stack_name, face_ids=face_ids, active_face=active_face)


class Element(pya.PCellDeclarationHelper):
    """Element PCell declaration.

    PCell parameters for an element are defined as class attributes of Param type.
    Elements have ports.
    """

    LIBRARY_NAME = "Element Library"
    LIBRARY_DESCRIPTION = "Superconducting quantum circuit library for elements."
    LIBRARY_PATH = "elements"

    a = Param(pdt.TypeDouble, "Width of center conductor", 10, unit="μm")
    b = Param(pdt.TypeDouble, "Width of gap", 6, unit="μm")
    n = Param(pdt.TypeInt, "Number of points on turns", 64)
    r = Param(pdt.TypeDouble, "Turn radius", 100, unit="μm")
    margin = Param(pdt.TypeDouble, "Margin of the protection layer", 5, unit="μm")
    face_ids = Param(pdt.TypeList, "Chip face IDs list", ["1t1", "2b1", "1b1", "2t1"])
    active_face = Param(pdt.TypeInt, "Active face when procession element", 0)
    display_name = Param(pdt.TypeString, "Name displayed in GUI (empty for default)", "")
    protect_opposite_face = Param(
        pdt.TypeBoolean,
        "Add ground grid avoidance on opposing face",
        False,
        docstring="This applies only on signal carrying elements that typically include some " "metal between gaps.",
    )
    opposing_face_id_groups = Param(
        pdt.TypeList, "Opposing face ID groups (list of lists)", [["1t1", "2b1"]], hidden=True
    )
    stack_name = Param(pdt.TypeString, "Name of the stack defined in stack_info.py", "default_stack")
    duplicate_face_ids = Param(
        pdt.TypeList,
        "Duplicate face IDs (list of lists), where the first face of each group is copied into other faces",
        [],
        hidden=True,
    )
    duplicate_layers = Param(
        pdt.TypeList,
        "Layers (list), which are copied into other faces when duplicate_face_ids are given",
        ["base_metal_gap", "base_metal_gap_wo_grid", "base_metal_addition"],
        hidden=True,
    )
    etch_opposite_face = Param(pdt.TypeBoolean, "Etch avoidance shaped gap on the opposite face too", False)
    etch_opposite_face_margin = Param(pdt.TypeDouble, "Margin of the opposite face etch shape", 5, unit="μm")

    _epr_show = Param(pdt.TypeBoolean, "Show geometry related to EPR simulation, if available", False)
    _epr_cross_section_cut = Param(pdt.TypeBoolean, "Show EPR cross section cuts, if available", False)
    _epr_counter = Param(pdt.TypeInt, "Internal counter to enable EPR preview", 0, hidden=True)

    def __init__(self):
        """"""
        super().__init__()

        cls = type(self)

        # We may need to redefine a Param object, because multiple classes may refer to the same Param object
        # due to inheritance, so modifying the existing Param object could affect other classes.
        def _redef_param(p, v, **kwargs):
            np = Param(p.data_type, p.description, v, **{**p.kwargs, **kwargs})
            np.__set_name__(cls, p.name)
            setattr(type(self), p.name, np)
            return np

        # Set and hide *_type parameter in classes inheriting from a * abstract class
        base = cls._get_abstract()
        if hasattr(base, "default_type") and getattr(base, "build") == getattr(Element, "build"):
            params = Param.get_all(base)
            mod = to_module_name(base.__name__)
            if f"{mod}_type" in params:
                subtype = to_library_name(cls.__name__)
                _redef_param(params[f"{mod}_type"], subtype, choices=[subtype], hidden=True)

        # create KLayout's PCellParameterDeclaration objects
        self._param_value_map = {}
        for name, p in sorted(cls.get_schema().items(), key=parameter_order_key):
            self._param_value_map[name] = len(self._param_decls)  # pylint: disable=access-member-before-definition

            self._add_parameter(name, p.data_type, p.description, default=p.default, **p.kwargs)

        # Allocate PCell parameters for partition regions to draw in GUI.
        # Partition region names are fetched from ``kqcircuits.simulations.epr.gui_config``
        # First need to clear old parameters in case KQC library was reloaded
        epr_part_reg_prefix = "_epr_part_reg_"
        self._param_value_map = {
            k: v for k, v in self._param_value_map.items() if not k.startswith(epr_part_reg_prefix)
        }
        self._param_decls = [x for x in self._param_decls if not x.name.startswith(epr_part_reg_prefix)]
        # Clearing class attributes somehow causes elements derived from superclasses that have
        # EPR partition regions to not load in GUI. Seems that not clearing attributes so far
        # does not cause bad side-effects
        # for attr in dir(type(self)):
        #     if attr.startswith(epr_part_reg_prefix):
        #         delattr(type(self), attr)
        # Now add the new parameters
        if to_library_name(cls.__name__) in epr_gui_visualised_partition_regions:
            for pr in epr_gui_visualised_partition_regions[to_library_name(cls.__name__)]:
                pr_name = f"{epr_part_reg_prefix}{pr}"
                self._param_value_map[pr_name] = len(self._param_decls)
                pr_desc = f"Show EPR partition region '{pr}'"
                param = Param(pdt.TypeBoolean, pr_desc, False)
                param.__set_name__(cls, pr_name)
                setattr(type(self), pr_name, param)
                self._add_parameter(pr_name, pdt.TypeBoolean, pr_desc, default=False)

    @staticmethod
    def create_cell_from_shape(layout, name):
        load_libraries(path=Element.LIBRARY_PATH)
        return layout.create_cell(name, Element.LIBRARY_NAME)

    @classmethod
    def create(cls, layout, library=None, **parameters) -> pya.Cell:
        """Create cell for this element in layout.

        Args:
            layout: pya.Layout object where this cell is created
            library: LIBRARY_NAME of the calling PCell instance
            **parameters: PCell parameters for the element as keyword arguments
        """
        cell = Element._create_cell(cls, layout, library, **parameters)
        setattr(cell, "length", lambda: get_cell_path_length(cell))
        return cell

    @classmethod
    def create_subtype(cls, layout, library=None, subtype=None, **parameters):
        """Create cell from an abstract class using the specified sub-class type.

        This is to be called from the ``create()`` function of abstract classes. It takes care of
        creating a code generated or a file based cell.

        Args:
            layout: pya.Layout object where this cell is created
            library: LIBRARY_NAME of the calling PCell instance
            subtype: name (str) of the desired sub-class of ``cls``
            **parameters: PCell parameters for the element as keyword arguments

        Return:
            tuple of the cell instance and a boolean indicating code generated cell
        """

        library_layout = (load_libraries(path=cls.LIBRARY_PATH)[cls.LIBRARY_NAME]).layout()

        if subtype is None:  # derive type from the class name
            subtype = to_library_name(cls.__name__)

        cl = cls._get_abstract()

        if subtype in library_layout.pcell_names():  # code generated
            pcell_class = type(library_layout.pcell_declaration(subtype))
            return Element._create_cell(pcell_class, layout, library, **parameters), True
        elif library_layout.cell(subtype):  # manually designed
            return layout.create_cell(subtype, cl.LIBRARY_NAME), False
        else:  # fallback is the default
            return cl.create_subtype(layout, library, cl.default_type, **parameters)

    @classmethod
    def create_with_refpoints(
        cls, layout, library=None, refpoint_transform=pya.DTrans(), rec_levels=None, **parameters
    ):
        """Convenience function to create cell and return refpoints too.

        Args:
            layout: pya.Layout object where this cell is created
            library: LIBRARY_NAME of the calling PCell instance
            refpoint_transform: transform for converting refpoints into target coordinate system
            rec_levels: recursion level when looking for refpoints from subcells. Set to 0 to disable recursion.
            **parameters: PCell parameters for the element, as keyword argument
        """
        cell = cls.create(layout, library, **parameters)
        refp = get_refpoints(layout.layer(default_layers["refpoints"]), cell, refpoint_transform, rec_levels)
        return cell, refp

    @property
    def stack(self) -> StackInfo:
        if self.stack_name not in stacks:
            raise ValueError(f"No stack named {self.stack_name} was found")
        return stacks[self.stack_name]

    def add_element(self, cls, **parameters):
        """Create a new cell for the given element in this layout.

        Args:
            cls: Element subclass to be created
            **parameters: PCell parameters for the element as keyword arguments

        Returns:
           the created cell
        """
        parameters["active_face"] = parameters.get("active_face", self.active_face)
        parameters = self.pcell_params_by_name(cls, **parameters)
        return cls.create(self.layout, library=self.LIBRARY_NAME, **parameters)

    def insert_cell(
        self, cell, trans=None, inst_name=None, label_trans=None, align_to=None, align=None, rec_levels=0, **parameters
    ):
        """Inserts a subcell into the present cell.

        It will use the given `cell` object or if `cell` is an Element class' name then directly
        take the provided keyword arguments to first create the cell object.

        If `inst_name` given, the refpoints of the cell are added to the `self.refpoints` with `inst_name` as a prefix,
        and also adds a label `inst_name` to "`"labels layer" at the `base` refpoint and `label_trans` transformation.

        Arguments:
            cell: cell object or Element class name
            trans: used transformation for placement. None by default, which places the subcell into the coordinate
                origin of the parent cell. If `align` and `align_to` arguments are used, `trans` is applied to the
                `cell` before alignment transform which allows for example rotation of the `cell` before placement.
            inst_name: possible instance name inserted into subcell properties under `id`. Default is None
            label_trans: relative transformation for the instance name label
            align_to: location in parent cell coordinates for alignment of cell. Can be either string indicating
                the parent refpoint name, `DPoint` or `DVector`. Default is None
            align: name of the `cell` refpoint aligned to argument `align_to`. Default is None
            rec_levels: recursion level when looking for refpoints from subcells. Set to 0 to disable recursion.
            **parameters: PCell parameters for the element, as keyword argument

        Return:
            tuple of placed cell instance and reference points with the same transformation
        """
        if isclass(cell):
            parameters = self.pcell_params_by_name(cell, **parameters)
            cell = cell.create(self.layout, library=self.LIBRARY_NAME, **parameters)

        if isinstance(align_to, str):
            align_to = self.refpoints[align_to]

        cell_inst, refpoints_abs = insert_cell_into(
            self.cell, cell, trans, inst_name, label_trans, align_to, align, rec_levels, **parameters
        )

        if inst_name is not None:
            # copies probing refpoints to chip level with unique names using subcell id property
            for ref_name, pos in refpoints_abs.items():
                new_name = f"{inst_name}_{ref_name}"
                self.refpoints[new_name] = pos
        return cell_inst, refpoints_abs

    def face(self, face_id=None):
        """Returns the face dictionary corresponding to face_id.

        The face dictionary contains key "id" for the face ID and keys for all the available layers in that face.

        Args:
            face_id: name or index of the face, default=0
        """
        if face_id is None:
            face_id = self.active_face
        return default_faces[resolve_face(face_id, self.face_ids)]

    def face_id_across_vac(self, face=None):
        if face is None:
            face = self.active_face
        return self.stack.get_face_info(resolve_face(face, self.face_ids)).face_id_across_vacuum

    def face_across_vac(self, face=None):
        face_id = self.face_id_across_vac(face)
        if face_id is None:
            return None
        return self.face_ids.index(face_id)

    def face_id_across_sub(self, face=None):
        if face is None:
            face = self.active_face
        return self.stack.get_face_info(resolve_face(face, self.face_ids)).face_id_across_substrate

    def face_across_sub(self, face=None):
        face_id = self.face_id_across_sub(face)
        if face_id is None:
            return None
        return self.face_ids.index(face_id)

    def get_face_above(self, face=None):
        if face is None:
            face = self.active_face
        face_id = resolve_face(face, self.face_ids)
        order = self.stack.physical_order_face_ids
        if face_id == order[-1]:
            raise ValueError(f"Current face_id {face_id} is the highest face")
        return self.face_ids.index(order[order.index(face_id) + 1])

    def get_face_below(self, face=None):
        if face is None:
            face = self.active_face
        face_id = resolve_face(face, self.face_ids)
        order = self.stack.physical_order_face_ids
        if face_id == order[0]:
            raise ValueError(f"Current face_id {face_id} is the lowest face")
        return self.face_ids.index(order[order.index(face_id) - 1])

    def pcell_params_by_name(self, cls=None, **parameters):
        """Give PCell parameters as a dictionary.

        Arguments:
            cls: Return only parameters present in this class. All by default.
            **parameters: Optionally update with other keyword arguments

        Returns:
            A dictionary of all PCell parameter names and corresponding current values.
        """
        keys = type(self).get_schema().keys()

        if cls is not None:  # filter keys by cls
            if Element.build == cls.build:  # Abstract class? Find subclass specified by *_type.
                cls = cls._get_abstract()
                mod_type = f"{to_module_name(cls.__name__)}_type"
                subtype = parameters[mod_type] if mod_type in parameters else getattr(self, mod_type, "")
                if subtype:
                    library_layout = (load_libraries(path=cls.LIBRARY_PATH)[cls.LIBRARY_NAME]).layout()
                    if subtype in library_layout.pcell_names():
                        cls = type(library_layout.pcell_declaration(subtype))
            keys = list(set(cls.get_schema().keys()) & set(keys))

        p = {k: self.__getattribute__(k) for k in keys if k != "refpoints"}  # pylint: disable=unnecessary-dunder-call
        return {**p, **parameters}

    def add_port(self, name, pos, direction=None, face_id=None, a=None, b=None, **port_properties):
        """Add a port location to the list of reference points as well as ports layer for netlist extraction

        Args:
            name: name for the port. Will be "decorated" for annotation layer, left as is for port layer. If evaluates
                to False, it will be replaced with `port`
            pos: pya.DVector or pya.DPoint marking the position of the port in the Element base
            direction: direction of the signal going _to_ the port to determine the location of the "corner" reference
                point which is used for waveguide direction. If evaluates to False as is the default, no corner point is
                added.
            face_id: name or index of the face, default=0
        """
        if face_id is None:
            face_id = self.active_face
        text = pya.DText(name, pos.x, pos.y)

        if hasattr(pya, "DTextWithProperties"):  # Klayout version 0.28 and 0.29 don't have DTextWithProperties
            props = {
                "face_id": face_id if isinstance(face_id, str) else self.face_ids[face_id],
                "a": a if a is not None else self.a,
                "b": b if b is not None else self.b,
                **port_properties,
            }
            prop_id = self.layout.properties_id(props)
            text_with_props = pya.DTextWithProperties(text, prop_id)
            self.cell.shapes(self.get_layer("ports", face_id)).insert(text_with_props)
        else:
            self.cell.shapes(self.get_layer("ports", face_id)).insert(text)

        port_name = name if "port" in name else ("port_" + name if name else "port")
        self.refpoints[port_name] = pos
        if direction:
            self.refpoints[port_name + "_corner"] = pos + direction / direction.length() * self.r

    def copy_port(self, name, cell_inst, new_name=None):
        """Copy a port definition from a different cell and instance; typically used to expose a specific subcell port.

        Args:
            name: Name of the port as it was specified to ``add_port``
            cell_inst: Instance of the cell, used to transform the port location correctly.
            new_name: Optionally rename the port
        """
        copy_name = name if new_name is None else new_name
        port_name = name if "port" in name else ("port_" + name if name else "port")
        port_corner_name = f"{port_name}_corner"

        # workaround for getting the cell due to KLayout bug, see
        # https://www.klayout.de/forum/discussion/1191/cell-shapes-cannot-call-non-const-method-on-a-const-reference
        # TODO: replace by `cell = cell_inst.cell` once KLayout bug is fixed (may be fixed in 0.27 but seems untested)
        cell = self.layout.cell(cell_inst.cell_index)

        cell_refpoints = self.get_refpoints(cell, cell_inst.dcplx_trans)
        for i in range(len(self.face_ids)):
            if "ports" in self.face(i):
                if name in get_refpoints(self.get_layer("ports", i), cell, cell_inst.dcplx_trans):
                    if port_corner_name in cell_refpoints:
                        self.add_port(
                            copy_name,
                            cell_refpoints[port_name],
                            cell_refpoints[port_corner_name] - cell_refpoints[port_name],
                            i,
                        )
                    else:
                        self.add_port(copy_name, cell_refpoints[port_name], face_id=i)
                    break

    @classmethod
    def get_schema(cls, noparents=False, abstract_class=None):
        """Returns the combined parameters of the class "cls" and all its ancestor classes.

        Args:
            noparents: If True then only return the parameters of "cls", not including ancestors.
            abstract_class: Return parameters up to this abstract class if specified.
        """
        schema = {}
        for pc in cls.__mro__:
            if not hasattr(pc, "LIBRARY_NAME"):
                break
            schema = {**Param.get_all(pc), **schema}
            if noparents or abstract_class == pc:  # not interested in more parent classes
                break
        return schema

    def produce_impl(self):
        """This method builds the PCell.

        Adds all refpoints to user properties and draws their names to the annotation layer.
        """
        self.refpoints = {}

        # Put general "infrastructure actions" here, before build()
        self.refpoints["base"] = pya.DPoint(0, 0)

        self.build()

        self.post_build()

        for name, refpoint in self.refpoints.items():
            text = pya.DText(name, refpoint.x, refpoint.y)
            self.cell.shapes(self.get_layer("refpoints")).insert(text)

    def coerce_parameters_impl(self):
        """Increments _epr_counter to force geometry regeneration on every parameter change.

        KLayout caches PCell geometry and skips produce_impl/post_build call on cache hit,
        returning cached layout instead. By incrementing _epr_counter on every coerce parameters call while
        _epr_show is active, we ensure KLayout always sees a novel parameter set and unconditionally
        rebuilds geometry — so post_build always runs and EPR preview markers are redrawn.
        """
        if not is_standalone_session() and self._epr_show:
            self._epr_counter += 1

    def etch_opposite_face_impl(self):
        """Implements the shape of the opposite face,
        which is etched out if ``etch_opposite_face`` is enabled.

        By default takes the contour of the shape.
        If overriden by a class implementing the ``Element`` class,
        a custom shape or custom behaviour can be implemented.
        """
        if self.etch_opposite_face:
            etch_shape = pya.Region(self.cell.begin_shapes_rec(self.get_layer("ground_grid_avoidance"))).merged()
            etch_shape.size((self.etch_opposite_face_margin - self.margin) / self.layout.dbu)
            protection = etch_shape.sized(self.margin / self.layout.dbu)
            opposite_face = self.face_id_across_vac()
            if opposite_face is not None:
                self.cell.shapes(self.get_layer("base_metal_gap_wo_grid", opposite_face)).insert(etch_shape)
                self.cell.shapes(self.get_layer("ground_grid_avoidance", opposite_face)).insert(protection)

    def duplicate_face_impl(self):
        """Duplicates the shapes from one face to others, if the ``duplicate_face_ids`` is enabled."""
        for faces in self.duplicate_face_ids:
            if len(faces) < 2:
                continue
            if not isinstance(faces, list):
                raise ValueError("faces have to be given as list of lists.")
            source_shapes = {
                n: self.cell.shapes(self.layout.layer(i))
                for n, i in self.face(faces[0]).items()
                if not self.cell.shapes(self.layout.layer(i)).is_empty()
            }
            for other_face in faces[1:]:
                for name, info in self.face(other_face).items():
                    if name in self.duplicate_layers:
                        target_shapes = self.cell.shapes(self.layout.layer(info))
                        if name in source_shapes:
                            target_shapes.assign(source_shapes[name].dup())
                        else:
                            target_shapes.clear()

    def build(self):
        """Child classes re-define this method to build the PCell."""

    def post_build(self):
        """Child classes may re-define this method for post-build operations."""
        self.etch_opposite_face_impl()
        self.duplicate_face_impl()
        if not is_standalone_session():
            layout_view = lay.LayoutView.current()
            if layout_view is not None:
                layout_view.clear_markers()
                if self._epr_show:
                    draw_epr_markers(self, layout_view)

    def display_text_impl(self):
        if self.display_name:
            return self.display_name
        return type(self).__name__

    def get_refpoints(self, cell, cell_transf=pya.DTrans(), rec_levels=None):
        """See `get_refpoints`."""
        return get_refpoints(self.layout.layer(default_layers["refpoints"]), cell, cell_transf, rec_levels)

    def get_layer(self, layer_name, face_id=None):
        """Returns the specified Layer object.

        Args:
            layer_name: layer name text
            face_id: Name or index of the face to use, default=0
        """
        if face_id is None:
            face_id = self.active_face
        if layer_name in default_layers:
            return self.layout.layer(default_layers[layer_name])
        else:
            return self.layout.layer(self.face(face_id)[layer_name])

    @staticmethod
    def _create_cell(elem_cls, layout, library=None, **parameters) -> pya.Cell:
        """Create cell for elem_cls in layout.

        This is separated from the class method `create` to enable invocation from classes where `create` is shadowed.

        Args:
            elem_cls: element class for which the cell is created
            layout: pya.Layout object where this cell is created
            library: LIBRARY_NAME of the calling PCell instance
            **parameters: PCell parameters for the element as keyword arguments
        """
        cell_library_name = to_library_name(elem_cls.__name__)
        if elem_cls.LIBRARY_NAME == library:  # Matthias' workaround: https://github.com/KLayout/klayout/issues/905
            return layout.create_cell(cell_library_name, parameters)
        else:
            load_libraries(path=elem_cls.LIBRARY_PATH)
            return layout.create_cell(cell_library_name, elem_cls.LIBRARY_NAME, parameters)

    @classmethod
    def _get_abstract(cls):
        """Helper function to return ``cls``'s abstract class, if available, otherwise just return ``cls``."""
        if not hasattr(cls, "default_type"):
            return cls
        prev = cls
        abstract = cls.__bases__[0]
        while hasattr(abstract, "default_type"):
            prev = abstract
            abstract = prev.__bases__[0]
        return prev

    def _add_parameter(
        self,
        name,
        value_type,
        description,
        default=None,
        unit=None,
        hidden=False,
        readonly=False,
        choices=None,
        docstring=None,
    ):
        """Creates a `pya.PCellParameterDeclaration` object and appends it to `self._param_decls`

        The arguments to this function define the PCellParameterDeclaration attributes with the same names,
        except:

            * `value_type` defines the `type` attribute
            * `docstring` is a more verbose parameter description, used in documentation generation.
            * `choices` argument is a list of `(description, value)` tuples. For convenience it also accepts
              self-describing, plain string elements, these will be converted to the expected tuple format.
        """
        # pylint: disable=unused-argument

        # create the PCellParameterDeclaration and add to self._param_decls
        param_decl = pya.PCellParameterDeclaration(name, value_type, description, default, unit)
        param_decl.hidden = hidden
        param_decl.readonly = readonly
        if choices is not None:
            if not isinstance(choices, list) and not isinstance(choices, tuple):
                raise ValueError("choices must be a list or tuple.")
            for choice in choices:
                if isinstance(choice, str):  # description-is-value shorthand
                    choice = (choice, choice)
                if len(choice) != 2:
                    raise ValueError("Each item in choices list/tuple must be a two-element array [description, value]")
                param_decl.add_choice(choice[0], choice[1])
        self._param_decls.append(param_decl)

    def raise_error_on_cell(self, error_msg, position=pya.DPoint()):
        """Replaces cell with error text in the annotation layer, and raises ValueError with the same error message.

        Args:
             error_msg: the error message
             position: location of the text center (optional)
        """
        self.cell.clear()
        error_text_cell = self.layout.create_cell(
            "TEXT", "Basic", {"layer": default_layers["annotations"], "text": error_msg, "mag": 10.0}
        )
        text_center = error_text_cell.bbox().center().to_dtype(self.layout.dbu)
        text_inst, _ = self.insert_cell(error_text_cell, pya.DTrans(position - text_center))
        text_inst.set_property("error_on_cell", error_msg)
        text_inst.set_property("error_on_cell_position", str(position))
        raise ValueError(error_msg)

    def add_protection(self, shape, face_id=None, protect_opposite_face=None):
        """Add ground grid avoidance shape on given face (and on opposing face if self.protect_opposite_face is True).
        Use this function to protect signal carrying elements that typically include some metal between gaps.
        Do not use this function with pure flip-chip connectors, TSVs, or airbridges that doesn't include metal gaps.

        Args:
             shape: The shape (Region, DPolygon, etc.) to add to ground_grid_avoidance layer
             face_id: Name or index of the primary face of ground_grid_avoidance layer, default=0
             protect_opposite_face: If the opposite face should have ground grid avoidance
        """
        if face_id is None:
            face_id = self.active_face
        face_id = resolve_face(face_id, self.face_ids)
        self.cell.shapes(self.get_layer("ground_grid_avoidance", face_id)).insert(shape)
        if protect_opposite_face is None:
            protect_opposite_face = self.protect_opposite_face
        if protect_opposite_face:
            if self.stack.ml_stack is not None:
                if face_id in self.stack.ml_stack:
                    if face_id not in self.stack.ml_stack[-2:]:
                        face_above = self.get_face_above(face_id)
                        self.cell.shapes(self.get_layer("ground_grid_avoidance", self.face_ids[face_above])).insert(
                            shape
                        )
                    if face_id != self.stack.ml_stack[0]:
                        face_below = self.get_face_below(face_id)
                        self.cell.shapes(self.get_layer("ground_grid_avoidance", self.face_ids[face_below])).insert(
                            shape
                        )
                elif self.stack.get_face_info(face_id).face_id_across_vacuum is not None:
                    opposite_face_id = self.face_id_across_vac(face_id)
                    self.cell.shapes(self.get_layer("ground_grid_avoidance", opposite_face_id)).insert(shape)

            elif self.stack.get_face_info(face_id).face_id_across_vacuum is not None:
                opposite_face_id = self.face_id_across_vac(face_id)
                self.cell.shapes(self.get_layer("ground_grid_avoidance", opposite_face_id)).insert(shape)

    @classmethod
    def get_sim_ports(cls, simulation, rec_levels=1):
        """List of RefpointToSimPort objects defining which refpoints
        should be turned to simulation ports for the given element class

        If not implemented for Element subclass, returns WaveguideToSimPort objects
        for each port in get_all_ports() which has a port_*_corner refpoint indicating its direction.


        When implementing this method, the best practice is for this method
        to have no "side effects", that is all code contained within this method
        should only serve to derive the list of RefpointToSimPort objects and nothing
        else: no change in element's geometry or parameter values.

        Args:
            cls: Element class, this is a class method
            simulation: Simulation object where a cell of this element class is placed.
                Use this argument if you need to decide certain arguments
                for RefpointToSimPort objects based on simulation's parameters
            rec_levels: recursion level when looking for refpoints from subcells. Defaults to 1.

        Returns:
            List of RefpointToSimPort objects
        """

        def _get_side(x: float, y: float) -> str:
            """Returns the side of simulation box a vector is pointing to"""
            sides = ["right", "top", "left", "bottom"]
            return sides[math.floor(((math.atan2(y, x) + math.pi / 4) % (2 * math.pi)) / (math.pi / 2))]

        ports = get_all_ports(simulation.layout, simulation.cell, rec_levels=rec_levels)
        refpoint_layer = simulation.layout.layer(default_layers["refpoints"])
        refpoints = get_refpoints(refpoint_layer, simulation.cell, rec_levels=rec_levels).dict()

        warn_klayout_version = True
        sim_ports = []
        for port_id, port_data in ports.items():
            port_name = f"port_{port_id}"
            port_corner = f"{port_name}_corner"
            port_prop = port_data["properties"]
            if port_corner not in refpoints:
                continue
            if not port_prop:
                # Check klayout version, if outdated, print this message
                if warn_klayout_version and not hasattr(pya, "DTextWithProperties"):
                    warn_klayout_version = False
                    logging.warning(
                        "You are attempting to call non-overloaded 'get_sim_ports' function "
                        f"on {cls.__name__} element using an outdated KLayout (< 0.30), which is not supported. "
                        "You can either update klayout pip library, or you can overload 'get_sim_ports' "
                        "to implement your own functionality."
                    )
                continue

            face = simulation.face_ids.index(port_prop["face_id"])
            side_v = refpoints[port_corner] - refpoints[port_name]
            side = _get_side(side_v.x, side_v.y)
            sim_ports.append(WaveguideToSimPort(port_name, a=port_prop["a"], b=port_prop["b"], face=face, side=side))

        return sim_ports
