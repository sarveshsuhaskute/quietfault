"""Calls the C model of a device directly."""

import ctypes as C

import numpy as np

from quietfault import csim
from quietfault.build import GuardSet, build_native


class Model:
    def __init__(self, device, **params):
        self.device = device
        self.dll = csim.load(build_native(device, GuardSet.of(device, device.shipped)).lib)
        self.dll.model_init.argtypes = [C.POINTER(C.c_double)] * 2
        self.dll.model_step.argtypes = [C.POINTER(C.c_double)] * 2 + [C.POINTER(C.c_bool), C.c_double]
        self.dll.model_sense.argtypes = [C.POINTER(C.c_double)] * 3
        for f in ("model_init", "model_step", "model_sense"):
            getattr(self.dll, f).restype = None
        values = {**device.raw["model"]["params"], **params}
        self.p = (C.c_double * 16)(*values.values())
        self.x = (C.c_double * 8)()
        self.dll.model_init(self.x, self.p)

    def __getitem__(self, name):
        return self.x[self.device.states.index(name)]

    def __setitem__(self, name, value):
        self.x[self.device.states.index(name)] = value

    def run(self, seconds, act0=False, act1=False, dt=None):
        dt = dt or self.device.dt
        act = (C.c_bool * 2)(act0, act1)
        for _ in range(int(round(seconds / dt))):
            self.dll.model_step(self.x, self.p, act, dt)
        return self

    def sense(self):
        s = (C.c_double * 3)()
        self.dll.model_sense(self.x, self.p, s)
        return np.array(s[: len(self.device.sensors)])
