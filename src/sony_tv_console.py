"""Build the Sony TV command-line client and format safe read results."""

from .communication.device_config import DeviceConfigError, load_tv_settings
from .communication.errors import (
    AuthenticationError, InvalidResponse, RPCError, TransportError, TransportTimeout,
)
from .communication.ircc import IRCCFault, SonyIRCCClient
from .communication.json_rpc import SonyJsonRpcClient
from .communication.sony_tv import SonyTVController, UnsupportedTVOperation


DEVICE_ERRORS = (
    DeviceConfigError, TransportError, InvalidResponse, RPCError,
    IRCCFault, UnsupportedTVOperation,
)


def open_controller() -> SonyTVController:
    """Load the ignored settings and prepare the clients without contacting the TV."""
    transport = load_tv_settings().create_transport()
    return SonyTVController(SonyJsonRpcClient(transport), SonyIRCCClient(transport))


def format_device_error(error: Exception) -> str:
    """Map known failures to fixed text without reproducing exception contents."""
    if isinstance(error, DeviceConfigError):
        return "Local TV configuration is missing, unreadable, or invalid."
    if isinstance(error, AuthenticationError):
        return "TV authentication rejected."
    if isinstance(error, TransportTimeout):
        return "TV request timed out."
    if isinstance(error, TransportError):
        return "TV transport request failed."
    if isinstance(error, InvalidResponse):
        return "TV response did not match the expected protocol."
    if isinstance(error, (RPCError, IRCCFault)):
        return "TV reported a device error."
    if isinstance(error, UnsupportedTVOperation):
        return "TV does not advertise that operation."
    return "Could not load the local TV settings."


def system_line(controller: SonyTVController) -> str:
    """Format the recognized model label."""
    return f"TV reports model {controller.system_information()}."


def power_line(controller: SonyTVController) -> str:
    """Format the reported power state."""
    return f"TV reports power {controller.power_status()}."


def audio_line(controller: SonyTVController) -> str:
    """Format audio mode and mute indicators without an external volume number."""
    result = controller.audio_information()
    mute = {True: "muted", False: "unmuted", None: "mute state unknown"}[result.muted]
    return f"TV reports {result.output}. TV mute indicator is {mute}."


def capabilities_line(controller: SonyTVController) -> str:
    """Format advertised relative commands without their raw codes."""
    capabilities = ", ".join(controller.remote_capabilities()) or "none"
    return f"Advertised relative volume commands are {capabilities}."


CHECKS = {
    "info": system_line,
    "status": power_line,
    "audio": audio_line,
    "capabilities": capabilities_line,
}
