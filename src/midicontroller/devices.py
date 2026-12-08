from dataclasses import dataclass


@dataclass(frozen=True)
class InputDevice:
    index: int
    name: str
    channels: int


def list_input_devices() -> list[InputDevice]:
    import sounddevice as sd

    found: list[InputDevice] = []
    for index, device in enumerate(sd.query_devices()):
        channels = int(device["max_input_channels"])
        if channels < 1:
            continue
        found.append(InputDevice(index=index, name=str(device["name"]), channels=channels))
    return found


def find_device(devices: list[InputDevice], name: str | None) -> InputDevice | None:
    if name:
        for device in devices:
            if device.name == name:
                return device
    return None
