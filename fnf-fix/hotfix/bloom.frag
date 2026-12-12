#pragma header

// Исправлено для телефонов (OpenGL ES / Adreno): все числа float, int приводится через float()
// Оптимизация: не больше 8 направлений x 4 шага = 32 выборки на пиксель (было без ограничения)
#define PI 3.1415926535897932384626433832795
#define TWO_PI (PI * 2.0)

uniform float brightness;
uniform float directions;
uniform int quality;
uniform float size;

void main() {
    vec2 uv = openfl_TextureCoordv.xy;
    vec4 color = flixel_texture2D(bitmap, uv);
    vec4 bloom = color;

    if (brightness == 1.0 && size == 0.0) {
        gl_FragColor = color;
        return;
    }

    float q = clamp(float(quality), 1.0, 4.0);   // защита от деления на 0 + лимит для телефона
    float dirs = clamp(directions, 1.0, 8.0);    // защита от бесконечного цикла + лимит
    float maxApply = 0.0;

    for (float d = 0.0; d < TWO_PI; d += TWO_PI / dirs) {
        for (float i = 1.0 / q; i <= 1.0; i += 1.0 / q) {
            float x_movement = (sin(d) * size * i) / openfl_TextureSize.y;
            float y_movement = (cos(d) * size * i) / openfl_TextureSize.x;
            bloom += flixel_texture2D(bitmap, uv + vec2(x_movement, y_movement));
            bloom *= mix(1.0, 1.0 - (i / q), step(0.0, x_movement) + step(0.0, y_movement));
            maxApply += 1.0;
        }
    }

    maxApply = max(maxApply, 1.0);
    float brightnessFactor = 1.0 - (1.0 / maxApply);
    bloom /= maxApply;

    float brightnessApply = brightness;
    if (brightness < 1.5)
        brightnessApply = mix(1.5, 0.0, abs(1.0 - ((brightness - 1.0) * 2.0)));

    gl_FragColor = color + ((bloom * brightnessFactor) * brightnessApply);
}
