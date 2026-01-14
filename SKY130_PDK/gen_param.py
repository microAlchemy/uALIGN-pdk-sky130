import json
import logging
import os
from math import sqrt, floor, ceil, log10
from copy import deepcopy
logger = logging.getLogger(__name__)

_UNIT_WARNINGS = set()


def _warn_once(key, message):
    if key in _UNIT_WARNINGS:
        return
    _UNIT_WARNINGS.add(key)
    logger.warning(message)


def _assume_microns():
    return os.getenv("ALIGN_SKY130_ASSUME_UM", "").lower() in {"1", "true", "yes", "on"}


def _coerce_length(value, label, block_name):
    raw = float(value)
    if _assume_microns() and abs(raw) >= 1e-3:
        _warn_once(
            (block_name, label),
            f"{block_name}: assuming {label}={raw} is in microns (set ALIGN_SKY130_ASSUME_UM=0 to disable)"
        )
        return raw * 1e-6
    return raw


def _coerce_area(value, block_name):
    raw = float(value)
    if _assume_microns() and abs(raw) >= 1e-6:
        _warn_once(
            (block_name, "AREA"),
            f"{block_name}: assuming AREA={raw} is in um^2 (set ALIGN_SKY130_ASSUME_UM=0 to disable)"
        )
        return raw * 1e-12
    return raw


def _get_multiplier(values, block_name):
    mult = 1.0
    for key in ("M", "MF", "MULT"):
        if key not in values:
            continue
        try:
            val = float(values[key])
        except (TypeError, ValueError):
            continue
        if val <= 0:
            continue
        mult *= val
    if mult > 0 and abs(mult - round(mult)) > 1e-9:
        _warn_once(
            (block_name, "MULT"),
            f"{block_name}: non-integer multiplier {mult} may round sizes unexpectedly"
        )
    return mult if mult > 0 else 1.0


def limit_pairs(pairs):
    # Hack to limit aspect ratios when there are a lot of choices
    if len(pairs) > 12:
        new_pairs = []
        log10_aspect_ratios = [-0.3, 0, 0.3]
        for l in log10_aspect_ratios:
            best_pair = min((abs(log10(newy) - log10(newx) - l), (newx, newy))
                            for newx, newy in pairs)[1]
            new_pairs.append(best_pair)
        return new_pairs
    else:
        return pairs

def add_primitive(primitives, block_name, block_args):
    if block_name in primitives:
        if not primitives[block_name] == block_args:
            logger.warning(f"Distinct devices mapped to the same primitive {block_name}: \
                             existing: {primitives[block_name]}\
                             new: {block_args}")
    else:
        logger.debug(f"Found primitive {block_name} with {block_args}")
        if 'x_cells' in block_args and 'y_cells' in block_args:
                x, y = block_args['x_cells'], block_args['y_cells']
                pairs = set()
                m = x*y
                y_sqrt = floor(sqrt(x*y))
                for y in range(y_sqrt, 0, -1):
                    if m % y == 0:
                        pairs.add((y, m//y))
                        pairs.add((m//y, y))
                    if y == 1:
                        break
                pairs = limit_pairs((pairs))
                for newx, newy in pairs:
                    concrete_name = f'{block_name}_X{newx}_Y{newy}'
                    if concrete_name not in primitives:
                        primitives[concrete_name] = deepcopy(block_args)
                        primitives[concrete_name]['x_cells'] = newx
                        primitives[concrete_name]['y_cells'] = newy
                        primitives[concrete_name]['abstract_template_name'] = block_name
                        primitives[concrete_name]['concrete_template_name'] = concrete_name
        else:
            primitives[block_name] = block_args
            primitives[block_name]['abstract_template_name'] = block_name
            primitives[block_name]['concrete_template_name'] = block_name

def gen_param(subckt, primitives, pdk_dir):
    block_name = subckt.name
    vt = subckt.elements[0].model
    values = subckt.elements[0].parameters
    generator_name = subckt.generator["name"].upper()
    if generator_name.startswith("CAP"):
        generator_name = "CAP"
    elif generator_name.startswith("RES"):
        generator_name = "RES"
    layers_json = pdk_dir / "layers.json"
    with open(layers_json, "rt") as fp:
        pdk_data = json.load(fp)
    design_config = pdk_data["design_info"]

    if len(subckt.elements) == 1:
        values = subckt.elements[0].parameters
    else:
        mvalues = {}
        for ele in subckt.elements:
            mvalues[ele.name] = ele.parameters

    if generator_name == 'CAP':

        length = None
        width = None
        size_label = None
        mult = _get_multiplier(values, block_name)
        if "L" in values and "W" in values and float(values["L"]) > 0 and float(values["W"]) > 0:
            length = round(_coerce_length(values["L"], "L", block_name) * 1E9, 4)
            width = round(_coerce_length(values["W"], "W", block_name) * 1E9, 4)
            if mult != 1:
                scale = sqrt(mult)
                length = round(length * scale, 4)
                width = round(width * scale, 4)
        elif "AREA" in values or "A" in values:
            area_key = "AREA" if "AREA" in values else "A"
            area = _coerce_area(values[area_key], block_name)
            assert area > 0, f"unrecognized area {area} for {block_name}"
            area *= mult
            side = sqrt(area * 1E18)
            length = round(side, 4)
            width = round(side, 4)
        elif "VALUE" in values:
            size = round(float(values["VALUE"]) * 1E15, 4)
            size *= mult
            size_label = size
            assert size <= design_config["max_size_cap"], \
                f"caps larger than {design_config['max_size_cap']}fF are not supported"
            # HACK for unit cap used in common centroid and support older SPICE
            length = int((sqrt(size/2))*1000)
            if length % 2 > 0:
                length += 1
            width = int((sqrt(size/2))*1000)
            if width % 2 > 0:
                width += 1
        else:
            raise AssertionError(
                f"unidentified capacitor size for {block_name}: expected VALUE, L/W, or AREA"
            )

        # TODO: use float in name
        if size_label is None:
            size_label = f"L={length} W={width}"
        logger.debug(f"Generating capacitor for:{block_name}, {size_label}")
        block_args = {
            'primitive': generator_name,
            'value':  [int(length), int(width)]
        }
        add_primitive(primitives, block_name, block_args)

    elif generator_name == 'RES':
        size = None
        mult = _get_multiplier(values, block_name)
        if "R" in values and float(values["R"]):
            size = round(float(values["R"]), 2)
        elif "VALUE" in values and float(values["VALUE"]):
            size = round(float(values["VALUE"]), 2)
        elif "L" in values and "W" in values:
            length = _coerce_length(values["L"], "L", block_name)
            width = _coerce_length(values["W"], "W", block_name)
            assert length > 0 and width > 0, \
                f"unrecognized L/W {length}/{width} for {block_name}"
            size = round((length / width) * design_config["unit_height_res"], 4)
            logger.warning(
                f"Resistor {block_name} uses L/W; mapping to size {size} with unit_height_res "
                f"{design_config['unit_height_res']}"
            )
        else:
            raise AssertionError(
                f"unidentified size for {block_name}: expected R/VALUE or L/W"
            )
        if mult != 1:
            size = size / mult
        # TODO: use float in name
        size = float(size)
        if size.is_integer():
            size = int(size)
        height = ceil(sqrt(float(size) / design_config["unit_height_res"]))
        logger.debug(f'Generating resistor for: {block_name} {size}')
        block_args = {
            'primitive': generator_name,
            'value': (height, float(size))
        }
        add_primitive(primitives, block_name, block_args)

    else:
        if generator_name != 'MOS':
            if any(tag in generator_name for tag in ('NMOS', 'PMOS', 'NFET', 'PFET')):
                generator_name = 'MOS'
            else:
                assert 'MOS' == generator_name, f'{generator_name} is not recognized'
        if "vt_type" in design_config:
            vt = [vt.upper() for vt in design_config["vt_type"] if vt.upper() in subckt.elements[0].model]
        mvalues = {}
        for ele in subckt.elements:
            mvalues[ele.name] = ele.parameters
        device_name_all = [*mvalues.keys()]
        device_name = next(iter(mvalues))
        model_name = subckt.elements[0].model.upper()
        if "NFET" in model_name or "NMOS" in model_name:
            model_hint = "NMOS"
        elif "PFET" in model_name or "PMOS" in model_name:
            model_hint = "PMOS"
        else:
            model_hint = None

        for key in mvalues:
            assert mvalues[key]["W"] != str, f"unrecognized size of device {key}:{mvalues[key]['W']} in {block_name}"
            w_m = _coerce_length(mvalues[key]["W"], "W", block_name)
            l_m = _coerce_length(mvalues[key]["L"], "L", block_name)
            mvalues[key]["W"] = w_m
            mvalues[key]["L"] = l_m
            w_nm = float(w_m) * 1E+9
            fin_pitch = design_config["Fin_pitch"]
            nfin_exact = w_nm / fin_pitch
            size = int(round(nfin_exact))
            if size < 1:
                size = 1
            if abs(nfin_exact - size) > 1e-6:
                logger.warning(
                    f"Width of device {key} in {block_name} ({w_nm}nm) is not a multiple of fin pitch "
                    f"{fin_pitch}nm; rounding NFIN to {size}"
                )
            mvalues[key]["NFIN"] = size
        name_arg = 'NFIN'+str(size)

        if 'NF' in mvalues[device_name].keys():
            for key in mvalues:
                assert int(mvalues[key]["NF"]), f"unrecognized NF of device {key}:{mvalues[key]['NF']} in {name}"
                nf = int(mvalues[key]["NF"])
                if nf % 2 != 0:
                    nf += 1
                    logger.warning(
                        f"NF must be even for device {key}:{mvalues[key]['NF']} in {block_name}; "
                        f"rounding to {nf}"
                    )
                    mvalues[key]["NF"] = nf
            name_arg = name_arg+'_NF'+str(int(mvalues[device_name]["NF"]))

        if 'M' in mvalues[device_name].keys():
            for key in mvalues:
                assert int(mvalues[key]["M"]), f"unrecognized M of device {key}:{mvalues[key]['M']} in {name}"
                if "PARALLEL" in mvalues[key].keys() and int(mvalues[key]['PARALLEL']) > 1:
                    mvalues[key]["PARALLEL"] = int(mvalues[key]['PARALLEL'])
                    mvalues[key]['M'] = int(mvalues[key]['M'])*int(mvalues[key]['PARALLEL'])
            name_arg = name_arg+'_M'+str(int(mvalues[device_name]["M"]))
            size = 0

        logger.debug(f"Generating lef for {block_name}")
        if isinstance(size, int):
            for key in mvalues:
                assert int(mvalues[device_name]["NFIN"]) == int(mvalues[key]["NFIN"]), f"W should be same for all devices in {name} {mvalues}"
                size_device = int(mvalues[key]["NF"])*int(mvalues[key]["M"])
                size = size + size_device
            no_units = ceil(size / (2*len(mvalues)))  # Factor 2 is due to NF=2 in each unit cell; needs to be generalized
            if any(x in block_name for x in ['DP', '_S']) and floor(sqrt(no_units/3)) >= 1:
                square_y = floor(sqrt(no_units/3))
            else:
                square_y = floor(sqrt(no_units))
            while no_units % square_y != 0:
                square_y -= 1
            yval = square_y
            xval = int(no_units / square_y)

        if 'SCM' in block_name:
            if int(mvalues[device_name_all[0]]["NFIN"])*int(mvalues[device_name_all[0]]["NF"])*int(mvalues[device_name_all[0]]["M"]) != \
                    int(mvalues[device_name_all[1]]["NFIN"])*int(mvalues[device_name_all[1]]["NF"])*int(mvalues[device_name_all[1]]["M"]):
                square_y = 1
                yval = square_y
                xval = int(no_units / square_y)

        block_args = {
            'primitive': generator_name,
            'value': mvalues[device_name]["NFIN"],
            'x_cells': xval,
            'y_cells': yval,
            'parameters': mvalues
        }
        if 'STACK' in mvalues[device_name].keys() and int(mvalues[device_name]["STACK"]) > 1:
            block_args['stack'] = int(mvalues[device_name]["STACK"])
        if vt:
            block_args['vt_type'] = vt[0]
        if model_hint:
            mvalues["model"] = model_hint
        add_primitive(primitives, block_name, block_args)
    return True
