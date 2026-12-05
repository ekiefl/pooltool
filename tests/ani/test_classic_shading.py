from collections.abc import Iterator

import pytest
from panda3d.core import RenderState, ShaderAttrib

import pooltool.ani.classic_shading as classic_shading
from pooltool.ani.animate import Interface
from pooltool.ani.classic_shading import (
    apply,
    make_post_shader,
    make_scene_shader,
    shader_source,
)


def test_core_profile_sources_are_glsl_330():
    frag = shader_source(classic_shading._SCENE_FRAG, True, False, 13)
    assert frag.startswith("#version 330\n#define MAX_LIGHTS 13\n#define USE_330\n")
    assert "varying " not in frag

    vert = shader_source(classic_shading._SCENE_VERT, True, True)
    assert vert.startswith("#version 330\n#define USE_330\n")
    assert "attribute " not in vert
    assert "varying " not in vert


def test_glsl_120_sources_stay_as_written():
    source = classic_shading._POST_FRAG
    assert shader_source(source, False, False) == source


def test_shaders_compile_on_the_graphics_backend(interface: Interface):
    pipeline = interface.simplepbr_pipeline
    gsg = interface.win.get_gsg()
    for shader in (
        make_scene_shader(pipeline.use_330, pipeline.max_lights),
        make_post_shader(pipeline.use_330),
    ):
        shader.prepare_now(gsg.get_prepared_objects(), gsg)
        assert not shader.get_error_flag()


@pytest.fixture
def pipeline_states(interface: Interface) -> Iterator[tuple[RenderState, RenderState]]:
    """The render node's and post-process quad's states, restored after the test."""
    pipeline = interface.simplepbr_pipeline
    render_state = pipeline.render_node.get_state()
    quad_state = pipeline._post_process_quad.get_state()
    yield render_state, quad_state
    pipeline.render_node.set_state(render_state)
    pipeline._post_process_quad.set_state(quad_state)


def _shader(state: RenderState):
    return state.get_attrib(ShaderAttrib).get_shader()


def test_advanced_shader_on_changes_nothing(interface: Interface, pipeline_states):
    pipeline = interface.simplepbr_pipeline
    render_state, quad_state = pipeline_states
    apply(pipeline, True, True)
    assert pipeline.render_node.get_state() == render_state
    assert pipeline._post_process_quad.get_state() == quad_state


def test_lights_off_keeps_the_default_shader_and_tonemapping(
    interface: Interface, pipeline_states
):
    pipeline = interface.simplepbr_pipeline
    _, quad_state = pipeline_states
    apply(pipeline, False, False)
    assert pipeline.render_node.has_attrib(ShaderAttrib)
    assert pipeline.render_node.get_shader() is None
    assert pipeline._post_process_quad.get_state() == quad_state


def test_lights_on_gets_classic_lighting_without_the_curve(
    interface: Interface, pipeline_states
):
    pipeline = interface.simplepbr_pipeline
    render_state, quad_state = pipeline_states
    apply(pipeline, False, True)
    scene = pipeline.render_node.get_shader()
    post = pipeline._post_process_quad.get_shader()
    assert scene is not None and scene != _shader(render_state)
    assert post is not None and post != _shader(quad_state)
