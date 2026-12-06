from collections.abc import Iterator

import pytest
from panda3d.core import DepthWriteAttrib, LightAttrib, NodePath

import pooltool.ani.classic_shading as classic_shading
from pooltool.ani.animate import FrameStepper, Game, Interface
from pooltool.ani.camera import cam
from pooltool.ani.environment import Environment, MoonEnvironment, make_environment
from pooltool.ani.environment.moon import MOON_GRAVITY
from pooltool.ani.globals import Global
from pooltool.ani.scene import SceneComponents, visual
from pooltool.config import EnvironmentName, settings
from pooltool.objects.ball.datatypes import BallParams
from pooltool.system.datatypes import System, multisystem

SHADOW_BUFFER_FRAMES = 2
"""Frames rendered before a light's shadow buffer is listed by the graphics engine"""


def _buffers() -> list[str]:
    engine = Global.base.graphicsEngine
    return sorted(engine.getWindow(i).getName() for i in range(engine.getNumWindows()))


def _camera_children() -> list[str]:
    return [child.getName() for child in Global.base.camera.getChildren()]


def _num_lights(node: NodePath) -> int:
    attrib = node.getAttrib(LightAttrib)
    return 0 if attrib is None else attrib.getNumOnLights()


def _open_scene(interface: Interface, shot: System) -> None:
    multisystem.reset()
    multisystem.append(shot.copy())
    interface.create_scene()


@pytest.fixture(params=list(EnvironmentName))
def environment(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> EnvironmentName:
    monkeypatch.setattr(settings.graphics, "environment", request.param)
    return request.param


@pytest.fixture
def moon(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings.graphics, "environment", EnvironmentName.MOON)


@pytest.fixture
def room(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings.graphics, "environment", EnvironmentName.ROOM)


@pytest.fixture
def game() -> Iterator[Game]:
    """A game without a window, whose system and ruleset are dropped afterwards"""
    ruleset = Global.game
    yield Game.__new__(Game)
    multisystem.reset()
    Global.game = ruleset


@pytest.fixture
def no_shadows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings.graphics, "shadows", False)


@pytest.fixture
def opened(interface: Interface, shots: list[System]) -> Iterator[None]:
    _open_scene(interface, shots[0])
    yield
    interface.close_scene()


@pytest.fixture
def shadows(interface: Interface, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Real shadows, from the settings through to the shader, restored afterwards.

    simplepbr doesn't recompile its shader when ``enable_shadows`` changes, so it is
    recompiled here.
    """
    pipeline = interface.simplepbr_pipeline
    enabled = pipeline.enable_shadows
    shader, lights = settings.graphics.shader, settings.graphics.lights
    for name in ("shadows", "shader", "lights"):
        monkeypatch.setattr(settings.graphics, name, True)
    pipeline.enable_shadows = True
    pipeline._recompile_pbr()
    yield
    pipeline.enable_shadows = enabled
    pipeline._recompile_pbr()
    classic_shading.apply(pipeline, shader, lights)


@pytest.mark.parametrize("name", list(EnvironmentName))
def test_every_scene_setting_makes_an_environment(name: EnvironmentName):
    assert isinstance(make_environment(name), Environment)


def test_moon_games_fall_with_the_moons_gravity(moon: None, game: Game):
    game._create_system()

    assert {b.params.g for b in multisystem.active.balls.values()} == {MOON_GRAVITY}


def test_room_games_keep_the_default_gravity(room: None, game: Game):
    game._create_system()

    gravity = BallParams.default(settings.gameplay.game_type).g
    assert {b.params.g for b in multisystem.active.balls.values()} == {gravity}


def test_closing_the_scene_leaves_nothing_behind(
    interface: Interface, shots: list[System], environment: EnvironmentName
):
    buffers = _buffers()
    _open_scene(interface, shots[0])
    Global.task_mgr.step()
    interface.close_scene()

    assert Global.render.find("scene").isEmpty()
    assert _camera_children() == ["cam"]
    assert _num_lights(Global.render) == 0
    assert _buffers() == buffers
    assert visual.environment is None


def test_environment_teardown_removes_its_nodes_and_lights(
    environment: EnvironmentName, opened: None
):
    scene = Global.render.find("scene")
    visual.teardown([SceneComponents.ENVIRONMENT])

    assert visual.environment is None
    assert {"room", "floor", "moon"}.isdisjoint(
        c.getName() for c in scene.getChildren()
    )
    assert _camera_children() == ["cam"]
    for node in (Global.render, scene, visual.table.get_node("table")):
        assert _num_lights(node) == 0


def test_scenes_alternate_between_games(
    interface: Interface, shots: list[System], monkeypatch: pytest.MonkeyPatch
):
    for name in (EnvironmentName.ROOM, EnvironmentName.MOON, EnvironmentName.ROOM):
        monkeypatch.setattr(settings.graphics, "environment", name)
        _open_scene(interface, shots[0])
        scene = Global.render.find("scene")
        try:
            assert scene.find("room").isEmpty() == (name is EnvironmentName.MOON)
            assert scene.find("moon").isEmpty() == (name is EnvironmentName.ROOM)
            assert _camera_children().count("sky") == (name is EnvironmentName.MOON)
        finally:
            interface.close_scene()


def test_room_can_be_turned_off_between_scenes(
    interface: Interface, shots: list[System], monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(settings.graphics, "environment", EnvironmentName.ROOM)
    monkeypatch.setattr(settings.graphics, "room", True)
    _open_scene(interface, shots[0])
    interface.close_scene()

    monkeypatch.setattr(settings.graphics, "room", False)
    _open_scene(interface, shots[0])
    try:
        assert Global.render.find("scene/room").isEmpty()
    finally:
        interface.close_scene()


@pytest.mark.parametrize(
    ("name", "caster"),
    [(EnvironmentName.ROOM, "slight_0"), (EnvironmentName.MOON, "moon_sun")],
)
def test_shadow_buffers_are_released_when_the_scene_closes(
    interface: Interface,
    shots: list[System],
    shadows: None,
    monkeypatch: pytest.MonkeyPatch,
    name: EnvironmentName,
    caster: str,
):
    monkeypatch.setattr(settings.graphics, "environment", name)
    _open_scene(interface, shots[0])
    try:
        for _ in range(SHADOW_BUFFER_FRAMES):
            Global.task_mgr.step()
        assert caster in _buffers()
    finally:
        interface.close_scene()
    assert caster not in _buffers()


def test_frame_stepper_replaces_the_previous_scene(
    interface: Interface, shots: list[System], moon: None
):
    size = (Global.base.win.getXSize(), Global.base.win.getYSize())
    for shot in shots:
        next(FrameStepper._iterator(interface, shot, size, 30.0))  # type: ignore

    try:
        assert len(Global.render.findAllMatches("scene")) == 1
        assert _camera_children().count("sky") == 1
    finally:
        interface.close_scene()


def test_moon_sky_stays_level_and_on_the_camera(moon: None, opened: None):
    sky = Global.base.camera.find("sky")
    for phi, theta in ((30.0, 5.0), (200.0, 40.0)):
        cam.rotate(phi=phi, theta=theta)
        assert tuple(sky.getHpr(Global.render)) == pytest.approx((0, 0, 0), abs=1e-4)
        assert tuple(sky.getPos(Global.render)) == pytest.approx(
            tuple(Global.base.camera.getPos(Global.render)), abs=1e-4
        )


def test_moon_fakes_the_table_shadow_without_real_shadows(
    moon: None, no_shadows: None, opened: None
):
    environment = visual.environment
    assert isinstance(environment, MoonEnvironment)
    assert not environment.model.find("table_shadow").isEmpty()


def test_moon_drops_the_fake_shadow_with_real_shadows(
    shadows: None, moon: None, opened: None
):
    environment = visual.environment
    assert isinstance(environment, MoonEnvironment)
    assert environment.model.find("table_shadow").isEmpty()


def test_moon_balls_cast_no_shadows(shadows: None, moon: None, opened: None):
    environment = visual.environment
    assert isinstance(environment, MoonEnvironment)
    (sun,) = environment.shadow_casters

    for ball in visual.balls.values():
        tag = ball.get_node("pos").getNetTag(sun.getTagStateKey())
        depth_write = sun.getTagState(tag).getAttrib(DepthWriteAttrib)
        assert depth_write is not None
        assert depth_write.getMode() == DepthWriteAttrib.M_off
