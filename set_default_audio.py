# -*- coding: utf-8 -*-
"""Set Windows default audio render endpoint via undocumented IPolicyConfig."""
from ctypes import HRESULT, POINTER, c_wchar_p, c_ulong
import comtypes
import comtypes.client
from comtypes import COMMETHOD, GUID, IUnknown


class IPolicyConfig(IUnknown):
    _iid_ = GUID("{f8679f50-850a-41cf-9c72-430f290290c8}")
    _methods_ = (
        COMMETHOD([], HRESULT, "GetMixFormat"),
        COMMETHOD([], HRESULT, "GetDeviceFormat"),
        COMMETHOD([], HRESULT, "ResetDeviceFormat"),
        COMMETHOD([], HRESULT, "SetDeviceFormat"),
        COMMETHOD([], HRESULT, "GetProcessingPeriod"),
        COMMETHOD([], HRESULT, "SetProcessingPeriod"),
        COMMETHOD([], HRESULT, "GetShareMode"),
        COMMETHOD([], HRESULT, "SetShareMode"),
        COMMETHOD([], HRESULT, "GetPropertyValue"),
        COMMETHOD([], HRESULT, "SetPropertyValue"),
        COMMETHOD([], HRESULT, "SetDefaultEndpoint",
                  (["in"], c_wchar_p, "wszId"), (["in"], c_ulong, "eRole")),
        COMMETHOD([], HRESULT, "SetEndpointVisibility"),
    )


CLSID_POLICY_CONFIG = GUID("{870af99c-171d-4f9e-af0d-e63df40c2bc9}")


def set_default_device(device_id):
    pc = comtypes.client.CreateObject(CLSID_POLICY_CONFIG, interface=IPolicyConfig)
    for role in (0, 1, 2):  # console, multimedia, communications
        hr = pc.SetDefaultEndpoint(device_id, role)
        assert hr == 0, f"SetDefaultEndpoint role={role} failed hr={hr:#x}"


if __name__ == "__main__":
    import sys
    from pycaw.pycaw import AudioUtilities
    name_frag = sys.argv[1] if len(sys.argv) > 1 else "Q27G2WG4"
    for d in AudioUtilities.GetAllDevices():
        if name_frag in d.FriendlyName:
            print(f"setting default: {d.FriendlyName} ({d.state})")
            set_default_device(d.id)
            print("done")
            break
    else:
        raise SystemExit(f"device not found: {name_frag}")
