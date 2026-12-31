"""Evidence gates for the reviewed Linuwu-Sense ABI. Metadata cannot enable writes."""
from pathlib import Path

DEVICE = Path("devices/platform/acer-wmi")
REVIEWED = "168E4B20C273E3937117FDF"
PREDATOR = ("PHN16-71 PHIN16-71 PHN16-72 PHN16-73 PH16-72 PH18-71 PH18-73 PTX17-71").split()
NITRO = ("AN16-41 AN16-42 AN16-43 AN17-51 AN515-57 AN515-58 AN517-41 AN517-54 ANV16-41 ANV16-71").split()
GROUPS = {**{"Predator " + s: "predator_sense" for s in PREDATOR},
          **{"Nitro " + s: "nitro_sense" for s in NITRO}}
DEFAULTS = dict(force_series="0", force_caps="-1", predator_v4="N", nitro_v4="N",
                experimental_ph315_predator_v4="N", ec_raw_mode="N")


def identify(root, read):
    dmi = root / "class/dmi/id"
    device = root / DEVICE
    group = GROUPS.get(read(dmi / "product_name"))
    mod = root / "module/linuwu_sense"
    try:
        bound = (device / "driver/module").resolve(strict=True)
    except (RuntimeError, OSError):
        return None, "No bound Acer driver"
    if bound != mod or read(mod / "initstate") != "live":
        return None, "Linuwu-Sense is not the active driver"
    if read(dmi / "sys_vendor") != "Acer" or not group:
        return None, "Unverified model. Acer writes disabled"
    if read(mod / "srcversion") != REVIEWED:
        return None, "Unreviewed module build. Check driver compatibility"
    if any(read(mod / "parameters" / k) != v for k, v in DEFAULTS.items()):
        return None, "Unverified module parameters"
    present = [g for g in ("predator_sense", "nitro_sense") if (device / g).exists() or (device / g).is_symlink()]
    if present != [group] or not (device / group).is_dir() or (device / group).resolve() != device / group:
        return None, "Missing or unexpected controller layout"
    return group, ""


def profile_provider(root, read):
    devices = list((root / "class/platform-profile").glob("platform-profile*"))
    return (len(devices) == 1 and read(devices[0] / "name") == "acer-wmi"
            and (devices[0] / "device").resolve() == root / DEVICE)


def local_v1_compatible(root, read):
    """V1 has narrower guarantees. Use its exact bytes only on the original laptop ABI."""
    return (read(root / "class/dmi/id/product_name") == "Predator PHN16-71"
            and identify(root, read)[0] == "predator_sense" and profile_provider(root, read))
