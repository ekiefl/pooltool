import math

from panda3d.core import (
    AmbientLight,
    ColorBlendAttrib,
    CompassEffect,
    DepthWriteAttrib,
    DirectionalLight,
    NodePath,
    RenderState,
    Vec3,
)

from pooltool.ani.constants import model_dir, no_shadow, shadow_tag
from pooltool.ani.environment.datatypes import Environment
from pooltool.ani.globals import Global
from pooltool.config import settings
from pooltool.objects.table.datatypes import Table
from pooltool.objects.table.render import TableRender
from pooltool.utils import panda_path

MODEL_PATH = model_dir / "moon" / "moon.glb"

MOON_GRAVITY = 1.62
"""The Moon's surface gravity (m/s^2), which the balls of a moon game fall with"""

SUN_COLOR = Vec3(1.0, 0.97, 0.92)
EARTHSHINE_COLOR = Vec3(0.55, 0.65, 0.85)
AMBIENT_COLOR = Vec3(0.07, 0.07, 0.08)

SUN_STRENGTH = 3.4
"""Strength of the sun with the advanced shader"""
EARTHSHINE_STRENGTH = 0.35
CLASSIC_STRENGTH_FACTOR = 1 / 3
"""Strength of the directional lights with the advanced shader off, relative to on

The classic shader has no 1/pi in its diffuse term.
"""

SHADOW_MAP_SIZE = 2048
SHADOW_CAMERA_DISTANCE = 20.0
"""Distance from the table to the sun's shadow camera (m)"""
SHADOW_MARGIN = 1.0
"""Ground beyond the table and its shadow covered by the shadow map (m)"""

FAKE_SHADOW_REACH = 0.6
"""Fraction of the table top's shadow offset that the fake shadow is moved by"""
FAKE_SHADOW_MARGIN = 0.5
"""Size added to the fake shadow beyond the table's outline, for its soft edges (m)"""
FAKE_SHADOW_LIFT = 0.003
"""Height of the fake shadow above the ground, to keep it from z-fighting (m)"""

SKY_DRAW_ORDER = ("stars_above", "stars", "stars_below", "sun", "earth")
"""The sky's parts, drawn in this order behind everything else"""
UNLIT_SKY = ("stars_above", "stars", "stars_below", "sun")
"""The sky's parts that shine by themselves"""
SUN_BRIGHTNESS = 6.0
"""Brightness of the sun's disc, which the tone mapping turns to white"""

ANISOTROPY = 8
"""Anisotropic filtering of the ground, which is mostly seen at a grazing angle"""


class MoonEnvironment(Environment):
    """A small moon under a starry sky, with the Earth above the horizon

    The scenery is the model built by ``pooltool/models/moon/moon.py``, whose
    docstring describes its parts. The ground goes below the table. The sky goes on the
    camera, keeping the scene's orientation, so that the stars, the sun, and the Earth
    stay put however the camera moves. The sun's disc and glare are added onto the
    stars. The sunlight lights the scene from the direction the model gives it, higher
    than the drawn sun, with a faint blue fill from the Earth (earthshine) and a little
    ambient light. The Earth is lit by the sunlight alone, so it shows a phase.

    With shadows on, the sun casts the table's shadow onto the ground. Nodes tagged
    with ``no_shadow``, such as the balls, which draw their own shadows, cast none.
    Otherwise a soft dark patch is laid on the ground roughly where the shadow would
    fall.
    """

    def init(self, table: Table) -> None:
        self.scene = Global.render.find("scene")
        self.model = Global.loader.loadModel(panda_path(MODEL_PATH))
        self.model.reparentTo(self.scene)
        self.model.setPos(table.w / 2, table.l / 2, -table.height)
        self.model.setName("moon")

        for texture in self.model.find("ground").findAllTextures():
            texture.setAnisotropicDegree(ANISOTROPY)

        self.sky = self.model.find("sky")
        self.sky.reparentTo(Global.base.camera)
        self.sky.setEffect(
            CompassEffect.make(
                Global.render, CompassEffect.P_rot | CompassEffect.P_scale
            )
        )
        self.sky.setDepthWrite(False)
        self.sky.setDepthTest(False)
        for sort, name in enumerate(SKY_DRAW_ORDER):
            self.sky.find(name).setBin("background", sort)
        for name in UNLIT_SKY:
            self.sky.find(name).setLightOff()
            self.sky.find(name).setShaderOff()
        self.sky.find("earth").setLightOff()

        sun = self.sky.find("sun")
        sun.setAttrib(
            ColorBlendAttrib.make(
                ColorBlendAttrib.M_add, ColorBlendAttrib.O_one, ColorBlendAttrib.O_one
            )
        )
        sun.setColorScale((*(SUN_COLOR * SUN_BRIGHTNESS), 1))

        self.sun_direction = Vec3(self.sky.find("sunlight").getPos()).normalized()
        self.earth_direction = Vec3(self.sky.find("earth").getPos()).normalized()

        casts_shadows = (
            settings.graphics.shadows
            and settings.graphics.shader
            and settings.graphics.lights
        )

        self.illuminated: list[tuple[NodePath, NodePath]] = []
        self.shadow_casters: list[DirectionalLight] = []
        if settings.graphics.lights:
            self._load_lights(table, casts_shadows)

        if casts_shadows:
            self.model.find("table_shadow").removeNode()
        else:
            self._place_fake_shadow(table)

    def _illuminate(self, node: NodePath, light: NodePath) -> None:
        node.setLight(light)
        self.illuminated.append((node, light))

    def _load_lights(self, table: Table, casts_shadows: bool) -> None:
        factor = 1.0 if settings.graphics.shader else CLASSIC_STRENGTH_FACTOR

        sun = DirectionalLight("moon_sun")
        sun.setColor((*(SUN_COLOR * SUN_STRENGTH * factor), 1))
        sun_np = self.model.attachNewNode(sun)
        table_center = Vec3(0, 0, table.height)
        sun_np.setPos(table_center + self.sun_direction * SHADOW_CAMERA_DISTANCE)
        sun_np.lookAt(table_center)
        if casts_shadows:
            box = TableRender(table).bounding_box()
            extent = max(box.x_max - box.x_min, box.y_max - box.y_min)
            film = extent + self._shadow_reach(table) + 2 * SHADOW_MARGIN
            sun.setShadowCaster(True, SHADOW_MAP_SIZE, SHADOW_MAP_SIZE)
            sun.getLens().setFilmSize(film, film)
            sun.getLens().setNearFar(1, 2 * SHADOW_CAMERA_DISTANCE)
            sun.setTagStateKey(shadow_tag)
            sun.setTagState(
                no_shadow,
                RenderState.make(DepthWriteAttrib.make(DepthWriteAttrib.M_off), 1),
            )
            self.shadow_casters.append(sun)

        earthshine = DirectionalLight("moon_earthshine")
        earthshine.setColor((*(EARTHSHINE_COLOR * EARTHSHINE_STRENGTH * factor), 1))
        earthshine_np = self.model.attachNewNode(earthshine)
        earthshine_np.lookAt(-self.earth_direction)

        ambient = AmbientLight("moon_ambient")
        ambient.setColor((*AMBIENT_COLOR, 1))
        ambient_np = self.model.attachNewNode(ambient)

        for light in (sun_np, earthshine_np, ambient_np):
            self._illuminate(self.scene, light)
        self._illuminate(self.sky.find("earth"), sun_np)

    def _shadow_reach(self, table: Table) -> float:
        """How far the table top's shadow falls from the table, horizontally"""
        elevation = math.asin(self.sun_direction.z)
        return table.height / math.tan(elevation)

    def _place_fake_shadow(self, table: Table) -> None:
        """Lay the soft shadow patch on the ground, off the table towards the shade"""
        box = TableRender(table).bounding_box()
        away = -Vec3(self.sun_direction.x, self.sun_direction.y, 0).normalized()
        shift = away * self._shadow_reach(table) * FAKE_SHADOW_REACH

        shadow = self.model.find("table_shadow")
        shadow.setPos(
            (box.x_min + box.x_max - table.w) / 2 + shift.x,
            (box.y_min + box.y_max - table.l) / 2 + shift.y,
            FAKE_SHADOW_LIFT,
        )
        shadow.setScale(
            box.x_max - box.x_min + abs(shift.x) + FAKE_SHADOW_MARGIN,
            box.y_max - box.y_min + abs(shift.y) + FAKE_SHADOW_MARGIN,
            1,
        )
        shadow.setLightOff()
        shadow.setShaderOff()
        shadow.setDepthWrite(False)

    def teardown(self) -> None:
        for node, light in self.illuminated:
            node.clearLight(light)
        self.illuminated = []
        for light in self.shadow_casters:
            light.setShadowCaster(False)
        self.shadow_casters = []
        self.sky.removeNode()
        self.model.removeNode()
