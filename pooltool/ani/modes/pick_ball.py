"""A mode for picking which ball to cue"""

from typing import ClassVar

import numpy as np

import pooltool.ani.tasks as tasks
import pooltool.ani.utils as autils
import pooltool.constants as c
import pooltool.ptmath as ptmath
from pooltool.ani.action import Action
from pooltool.ani.camera import cam
from pooltool.ani.constants import ball_highlight
from pooltool.ani.globals import Global
from pooltool.ani.modes.datatypes import BaseMode, Mode
from pooltool.ani.mouse import MouseMode, mouse
from pooltool.ani.scene import SceneController
from pooltool.objects.ball.render import BallRender

FONT_OPACITY = 0.95


def cueable_balls(scene: SceneController) -> list[BallRender]:
    """The on-table balls the current shot's rules allow to be cued

    A cueable list of None means the rules place no restriction, so every ball on the
    table can be cued.
    """
    cueable = Global.game.shot_constraints.cueable
    return [
        ball
        for ball_id, ball in scene.balls.items()
        if ball._ball.state.s in c.on_table and (cueable is None or ball_id in cueable)
    ]


class PickBallMode(BaseMode):
    name = Mode.pick_ball
    default_keymap: ClassVar[dict[Action, bool]] = {
        Action.quit: False,
        Action.pick_ball: True,
        Action.done: False,
    }

    def enter(self):
        mouse.mode(MouseMode.RELATIVE)

        self.closest_ball = None

        self.register_keymap_event("escape", Action.quit, True)
        self.register_keymap_event("q", Action.pick_ball, True)
        self.register_keymap_event("q-up", Action.pick_ball, False)
        self.register_keymap_event("mouse1-up", "done", True)

        self.has_choice = len(cueable_balls(self.scene)) > 1
        if self.has_choice:
            title = 'Select a ball to cue. Click to confirm while holding "q".'
        else:
            title = "Only one ball can be cued this shot."
        self.instruction_message = autils.TextOverlay(
            title=title,
            frame_color=(0, 0, 0, 0.0),
            title_pos=(0, 0, 0.6),
            text_fg=(1, 1, 1, FONT_OPACITY),
            text_scale=0.05,
        )
        self.instruction_message.show()

        tasks.add(self.pick_ball_task, "pick_ball_task")
        tasks.add(self.shared_task, "shared_task")

    def exit(self):
        self.remove_ball_highlight()
        self.instruction_message.hide()
        tasks.remove("shared_task")
        tasks.remove("pick_ball_task")

    def pick_ball_task(self, task):
        if not self.keymap[Action.pick_ball]:
            Global.mode_mgr.change_mode(Global.mode_mgr.last_mode)
            return task.done

        if not self.has_choice:
            return task.cont

        cam.move_fixation_via_mouse()

        closest = self.find_closest_ball()
        if closest != self.closest_ball:
            self.remove_ball_highlight()
            self.closest_ball = closest
            self.ball_highlight = self.closest_ball.get_node("pos")
            self.add_ball_highlight()

        if self.keymap["done"]:
            self.remove_ball_highlight()
            ball_id = self.closest_ball._ball.id
            if ball_id is not None:
                self.scene.multisystem.active.cue.cue_ball_id = ball_id
                self.scene.cue.init_focus(self.scene.balls[ball_id])
                Global.game.log.add_msg(
                    f"Now cueing the {self.scene.multisystem.active.cue.cue_ball_id} ball",
                    sentiment="neutral",
                )
            Global.mode_mgr.change_mode(Mode.aim)
            return task.done

        return task.cont

    def remove_ball_highlight(self):
        if self.closest_ball is not None and tasks.has("pick_ball_highlight_animation"):
            node = self.closest_ball.get_node("pos")
            node.setScale(node.getScale() / ball_highlight["ball_factor"])
            self.closest_ball.get_node("shadow").setAlphaScale(1)
            self.closest_ball.get_node("shadow").setScale(1)
            self.closest_ball.set_render_state_as_object_state()
            tasks.remove("pick_ball_highlight_animation")

    def add_ball_highlight(self):
        if self.closest_ball is not None:
            tasks.add(
                self.pick_ball_highlight_animation, "pick_ball_highlight_animation"
            )
            node = self.closest_ball.get_node("pos")
            node.setScale(node.getScale() * ball_highlight["ball_factor"])

    def pick_ball_highlight_animation(self, task):
        phase = task.time * ball_highlight["ball_frequency"]

        new_height = ball_highlight["ball_offset"] + ball_highlight[
            "ball_amplitude"
        ] * np.sin(phase)
        self.ball_highlight.setZ(new_height)

        new_alpha = ball_highlight["shadow_alpha_offset"] + ball_highlight[
            "shadow_alpha_amplitude"
        ] * np.sin(-phase)
        new_scale = ball_highlight["shadow_scale_offset"] + ball_highlight[
            "shadow_scale_amplitude"
        ] * np.sin(phase)
        self.closest_ball.get_node("shadow").setAlphaScale(new_alpha)
        self.closest_ball.get_node("shadow").setScale(new_scale)

        return task.cont

    def find_closest_ball(self) -> BallRender:
        cam_fixation = cam.fixation.getPos()
        return min(
            cueable_balls(self.scene),
            key=lambda ball: ptmath.norm3d(ball._ball.state.rvw[0] - cam_fixation),
        )
