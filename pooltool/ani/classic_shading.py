"""Classic lighting for when the advanced shader is off

With ``graphics.shader`` off, pooltool used to draw the scene with Panda3D's default
shader and then run simplepbr's tonemapping curve over the result. The default shader
ignores lights and material factors, so the picture came out pale and flat: no shape on
the balls, the balls' blob shadows (a black, nearly transparent material) as white
discs, and whites pulled down to about 0.84 by the curve.

With lights on, this mode now draws the scene with fixed-function style lighting,
computed per pixel: the base color (material factor x vertex color x color scale x
texture) times the ambient light plus the Lambert term of every light (with the same
attenuation and spot cone as simplepbr), clamped to 1, plus emission. There is no
specular and there are no shadow maps, so the mode keeps its simple look. The
post-processing pass leaves out the curve and only encodes the result to sRGB, so a
fully lit surface shows its texture's own colors.

With lights off, nothing changes: the default (unlit) shader and the usual tonemapping.
"""

from __future__ import annotations

import simplepbr
from panda3d.core import Shader

_SCENE_VERT = """\
#version 120

uniform mat4 p3d_ProjectionMatrix;
uniform mat4 p3d_ModelViewMatrix;
uniform mat3 p3d_NormalMatrix;
uniform mat4 p3d_TextureMatrix;

attribute vec4 p3d_Vertex;
attribute vec4 p3d_Color;
attribute vec3 p3d_Normal;
attribute vec2 p3d_MultiTexCoord0;

varying vec3 v_view_position;
varying vec3 v_view_normal;
varying vec4 v_color;
varying vec2 v_texcoord;

void main() {
    vec4 view_position = p3d_ModelViewMatrix * p3d_Vertex;
    v_view_position = view_position.xyz;
    v_view_normal = normalize(p3d_NormalMatrix * p3d_Normal);
    v_color = p3d_Color;
    v_texcoord = (p3d_TextureMatrix * vec4(p3d_MultiTexCoord0, 0, 1)).xy;
    gl_Position = p3d_ProjectionMatrix * view_position;
}
"""

_SCENE_FRAG = """\
#version 120

#ifdef USE_330
    #define texture2D texture
#endif

uniform struct p3d_MaterialParameters {
    vec4 baseColor;
    vec4 emission;
} p3d_Material;

uniform struct p3d_LightSourceParameters {
    vec4 position;
    vec4 diffuse;
    vec3 attenuation;
    vec3 spotDirection;
    float spotCosCutoff;
} p3d_LightSource[MAX_LIGHTS];

uniform struct p3d_LightModelParameters {
    vec4 ambient;
} p3d_LightModel;

uniform vec4 p3d_ColorScale;
uniform vec4 p3d_TexAlphaOnly;

uniform sampler2D p3d_TextureModulate;
uniform sampler2D p3d_TextureEmission;

const float SPOTSMOOTH = 0.001;
const float LIGHT_CUTOFF = 0.001;

varying vec3 v_view_position;
varying vec3 v_view_normal;
varying vec4 v_color;
varying vec2 v_texcoord;

#ifdef USE_330
out vec4 o_color;
#endif

void main() {
    vec4 base_color = p3d_Material.baseColor * v_color * p3d_ColorScale
        * (texture2D(p3d_TextureModulate, v_texcoord) + p3d_TexAlphaOnly);
    vec3 n = normalize(v_view_normal);

    vec3 light_sum = p3d_LightModel.ambient.rgb;
    for (int i = 0; i < MAX_LIGHTS; ++i) {
        vec3 lightcol = p3d_LightSource[i].diffuse.rgb;
        if (dot(lightcol, lightcol) < LIGHT_CUTOFF) {
            continue;
        }
        vec3 light_pos = p3d_LightSource[i].position.xyz
            - v_view_position * p3d_LightSource[i].position.w;
        vec3 l = normalize(light_pos);
        float dist = length(light_pos);
        vec3 att = p3d_LightSource[i].attenuation;
        float attenuation = 1.0 / (att.x + att.y * dist + att.z * dist * dist);
        float spotcos = dot(normalize(p3d_LightSource[i].spotDirection), -l);
        float spotcutoff = p3d_LightSource[i].spotCosCutoff;
        float spot = (spotcutoff > SPOTSMOOTH)
            ? smoothstep(spotcutoff - SPOTSMOOTH, spotcutoff + SPOTSMOOTH, spotcos)
            : 1.0;
        float n_dot_l = clamp(dot(n, l), 0.0, 1.0);
        light_sum += lightcol * (n_dot_l * spot * attenuation);
    }

    vec3 emission = p3d_Material.emission.rgb
        * texture2D(p3d_TextureEmission, v_texcoord).rgb;
    vec4 color = vec4(min(light_sum, vec3(1.0)) * base_color.rgb + emission,
                      base_color.a);

#ifdef USE_330
    o_color = color;
#else
    gl_FragColor = color;
#endif
}
"""

_POST_VERT = """\
#version 120

uniform mat4 p3d_ModelViewProjectionMatrix;

attribute vec4 p3d_Vertex;
attribute vec2 p3d_MultiTexCoord0;

varying vec2 v_texcoord;

void main() {
    v_texcoord = p3d_MultiTexCoord0;
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
}
"""

_POST_FRAG = """\
#version 120

#ifdef USE_330
    #define texture2D texture
#endif

uniform sampler2D tex;
uniform float exposure;

varying vec2 v_texcoord;

#ifdef USE_330
out vec4 o_color;
#endif

vec3 linear_to_srgb(vec3 c) {
    vec3 lo = c * 12.92;
    vec3 hi = 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055;
    return mix(hi, lo, vec3(lessThanEqual(c, vec3(0.0031308))));
}

void main() {
    vec4 tex_color = texture2D(tex, v_texcoord);
    vec3 color = clamp(tex_color.rgb * exposure, 0.0, 1.0);
    color = linear_to_srgb(color);
#ifdef USE_330
    o_color = vec4(color, tex_color.a);
#else
    gl_FragColor = vec4(color, tex_color.a);
#endif
}
"""


def shader_source(
    source: str, *, use_330: bool, vertex: bool, max_lights: int | None = None
) -> str:
    """Turn one of the GLSL 1.20 sources above into the version Panda3D will compile

    Like simplepbr's own shaders: written for GLSL 1.20 and, when the window runs a
    core profile (``use_330``), rewritten to GLSL 3.30.
    """
    version, body = source.split("\n", 1)
    assert version == "#version 120"

    defines = []
    if max_lights is not None:
        defines.append(f"#define MAX_LIGHTS {max_lights}")

    if use_330:
        version = "#version 330"
        defines.append("#define USE_330")
        if vertex:
            body = body.replace("attribute ", "in ").replace("varying ", "out ")
        else:
            body = body.replace("varying ", "in ")

    return "\n".join([version, *defines, body])


def make_scene_shader(*, use_330: bool, max_lights: int) -> Shader:
    """The classic lighting shader for the scene"""
    return Shader.make(
        Shader.SL_GLSL,
        shader_source(_SCENE_VERT, use_330=use_330, vertex=True),
        shader_source(
            _SCENE_FRAG, use_330=use_330, vertex=False, max_lights=max_lights
        ),
    )


def make_post_shader(*, use_330: bool) -> Shader:
    """The post-processing shader: exposure, clamp and sRGB encoding, no curve"""
    return Shader.make(
        Shader.SL_GLSL,
        shader_source(_POST_VERT, use_330=use_330, vertex=True),
        shader_source(_POST_FRAG, use_330=use_330, vertex=False),
    )


def apply(pipeline: simplepbr.Pipeline, *, shader: bool, lights: bool) -> None:
    """Set up the shading for the advanced shader being off

    Call it after every ``simplepbr.init``, which puts simplepbr's own shader on the
    render node. With the advanced shader on, nothing is changed.
    """
    if shader:
        return

    if not lights:
        pipeline.render_node.set_shader_off()
        return

    pipeline.render_node.set_shader(
        make_scene_shader(use_330=pipeline.use_330, max_lights=pipeline.max_lights)
    )
    # simplepbr has no public way to swap its post-processing shader. The quad keeps
    # its inputs (the scene texture ``tex`` and ``exposure``).
    pipeline._post_process_quad.set_shader(make_post_shader(use_330=pipeline.use_330))
