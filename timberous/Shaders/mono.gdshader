shader_type canvas_item;

uniform sampler2D screen_tax : hint_screen_texture, filter_nearest;
uniform float gray_amount : hint_range(0.0, 1.0) = 0.7;

void fragment() {
	vec3 c = texture(screen_tax, SCREEN_UV).rgb;
	float g = dot(c, vec3(0.299, 0.587, 0.114));
	COLOR = vec4(mix(c, vec3(g), gray_amount), 0.9);
}
