from types import SimpleNamespace

from panda3d.core import NodePath, Shader, ShaderAttrib

import pooltool.ani.classic_shading as classic_shading
from pooltool.ani.classic_shading import (
    apply,
    make_post_shader,
    make_scene_shader,
    shader_source,
)


def _pipeline() -> SimpleNamespace:
    """Just the parts of a simplepbr pipeline that ``apply`` touches"""
    return SimpleNamespace(
        render_node=NodePath("render"),
        _post_process_quad=NodePath("post_process_quad"),
        use_330=True,
        max_lights=13,
    )


def _has_shader_attrib(node: NodePath) -> bool:
    return node.has_attrib(ShaderAttrib.get_class_type())


def test_core_profile_sources_are_glsl_330():
    frag = shader_source(
        classic_shading._SCENE_FRAG, use_330=True, vertex=False, max_lights=13
    )
    assert frag.startswith("#version 330\n#define MAX_LIGHTS 13\n#define USE_330\n")
    assert "varying " not in frag

    vert = shader_source(classic_shading._SCENE_VERT, use_330=True, vertex=True)
    assert vert.startswith("#version 330\n#define USE_330\n")
    assert "attribute " not in vert
    assert "varying " not in vert


def test_glsl_120_sources_stay_as_written():
    source = classic_shading._POST_FRAG
    assert shader_source(source, use_330=False, vertex=False) == source


def test_shaders_are_made():
    assert isinstance(make_scene_shader(use_330=True, max_lights=13), Shader)
    assert isinstance(make_post_shader(use_330=True), Shader)


def test_advanced_shader_on_changes_nothing():
    pipeline = _pipeline()
    apply(pipeline, shader=True, lights=True)  # type: ignore[arg-type]
    assert not _has_shader_attrib(pipeline.render_node)
    assert not _has_shader_attrib(pipeline._post_process_quad)


def test_lights_off_keeps_the_default_shader_and_tonemapping():
    pipeline = _pipeline()
    apply(pipeline, shader=False, lights=False)  # type: ignore[arg-type]
    assert _has_shader_attrib(pipeline.render_node)
    assert pipeline.render_node.get_shader() is None
    assert not _has_shader_attrib(pipeline._post_process_quad)


def test_lights_on_gets_classic_lighting_without_the_curve():
    pipeline = _pipeline()
    apply(pipeline, shader=False, lights=True)  # type: ignore[arg-type]
    assert pipeline.render_node.get_shader() is not None
    assert pipeline._post_process_quad.get_shader() is not None
