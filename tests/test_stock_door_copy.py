#!/usr/bin/env python3
"""bp_templates.stock_door_copy: a same-named copy of a stock door takes the stock door as its twin; nothing else does."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
import bp_templates as bt
assert bt.stock_door_copy("BP_GenericProximityDoor", "BP_GenericProximityDoor")
assert not bt.stock_door_copy("BP_GauntletRedeemerDoor", "BP_GenericProximityDoor")
assert not bt.stock_door_copy("BP_RedFlagBase", "BP_RedFlagBase")
assert not bt.stock_door_copy("ElevatorDoor", "ElevatorDoor")
print("stock door copy: ok")
