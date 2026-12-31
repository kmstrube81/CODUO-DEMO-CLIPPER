"""Field tables. Each field is (name, engine struct offset, wire bits)."""
import json
from importlib.resources import files

_T = json.loads((files(__package__) / "data" / "tables.json").read_text("utf-8"))

ENTITY, VEHICLE, PLAYER, CLIENT = _T["E"], _T["V"], _T["P"], _T["C"]
MEANS_OF_DEATH = _T["mods"]
HUFF_LEFT, HUFF_RIGHT, HUFF_SYMBOL = _T["huffL"], _T["huffR"], _T["huffS"]

ENTITY_BITS = [f[2] for f in ENTITY]
VEHICLE_BITS = [f[2] for f in VEHICLE]
PLAYER_BITS = [f[2] for f in PLAYER]
CLIENT_BITS = [f[2] for f in CLIENT]
HUD_BITS = [32, 4, 0, 10, 10, 2, 2, 32, 4, 8, 8, 10, 10, 0, 32, 32, 16, 32, 16,
            10, 0, 8, 10, 32, 16, 10, 10, 32, 32, 32]
OBJECTIVE_BITS = [0, 0, 0, 12, 10, 4]
STAT_KINDS = "sssbsB"           # s = short, b = 6 bits, B = byte

# Vehicles send the same entity fields in a different order.
_by_offset = {f[1]: i for i, f in enumerate(ENTITY)}
VEHICLE_SLOTS = [_by_offset[f[1]] for f in VEHICLE]

ENTITY_INDEX = {f[0]: i for i, f in enumerate(ENTITY)}
PLAYER_INDEX = {f[0]: i for i, f in enumerate(PLAYER)}
CLIENT_INDEX = {f[0]: i for i, f in enumerate(CLIENT)}

ET_VEHICLE = 12
EMPTY_ENTITY = [0] * len(ENTITY)
EMPTY_CLIENT = [0] * len(CLIENT)
EMPTY_HUD = [0] * len(HUD_BITS)
EMPTY_PLAYER = dict(f=[0] * len(PLAYER), stats=[0] * 6, ammo=[0] * 64,
                    clip=[0] * 64, obj=[[0] * 7] * 16, hud=([], []))
