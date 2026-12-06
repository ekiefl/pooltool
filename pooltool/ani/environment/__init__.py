from pooltool.ani.environment.datatypes import Environment
from pooltool.ani.environment.moon import MoonEnvironment
from pooltool.ani.environment.room import RoomEnvironment
from pooltool.config import EnvironmentName

ENVIRONMENTS: dict[EnvironmentName, type[Environment]] = {
    EnvironmentName.ROOM: RoomEnvironment,
    EnvironmentName.MOON: MoonEnvironment,
}


def make_environment(name: EnvironmentName) -> Environment:
    """A new, unloaded environment of the named scenery"""
    return ENVIRONMENTS[name]()


__all__ = [
    "ENVIRONMENTS",
    "Environment",
    "MoonEnvironment",
    "RoomEnvironment",
    "make_environment",
]
