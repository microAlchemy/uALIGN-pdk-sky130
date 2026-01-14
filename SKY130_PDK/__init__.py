from .cap import CapGenerator
from .res import ResGenerator
from .mos import MOSGenerator
from .guard_ring import RingGenerator
from align.primitive.default.via import ViaArrayGenerator


def generator_class(name):
    name_l = name.lower()
    if "generator" in name_l:
        return False
    if name_l in {"resistor", "res", "res_2t"}:
        return ResGenerator
    if name_l in {
        "nmos",
        "pmos",
        "nfet",
        "pfet",
        "nmos_rvt",
        "pmos_rvt",
        "nmos_lvt",
        "pmos_lvt",
        "nmos_hvt",
        "pmos_hvt",
    }:
        return MOSGenerator
    if name_l in {"cap", "cap_2t"}:
        return CapGenerator
    if not name_l.startswith("sky130_fd_pr__"):
        return False
    if "nfet" in name_l or "nmos" in name_l:
        return MOSGenerator
    if "pfet" in name_l or "pmos" in name_l:
        return MOSGenerator
    if "cap_" in name_l:
        return CapGenerator
    if "res_" in name_l:
        return ResGenerator
    return False
