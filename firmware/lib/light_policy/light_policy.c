#include "light_policy.h"

/* Duty cycle of each brightness level, in percent. */
static const uint8_t level_percent[LIGHT_POLICY_LEVELS] = {5, 15, 35, 65, 100};

void light_policy_init(struct light_policy *policy, uint32_t on_time_ms, uint8_t level,
		       uint8_t colour)
{
	*policy = (struct light_policy){
		.on_time_ms = on_time_ms,
		.level = level < LIGHT_POLICY_LEVELS ? level : 0,
		.colour = colour < LIGHT_COLOUR_COUNT ? colour : LIGHT_COLOUR_WARM,
	};
}

bool light_policy_lit(const struct light_policy *policy)
{
	return policy->lit;
}

/* Motion mode. Sets policy->lit. */
static void motion_mode(struct light_policy *policy, const struct light_inputs *in, int64_t now_ms,
			bool entered)
{
	const bool rising = in->motion && !policy->motion;
	const bool falling = !in->motion && policy->motion;

	if (!policy->lit) {
		/* The LEDs are off, so the light reading is not of their own light. */
		policy->lit = rising && in->dark;
	}
	if (!policy->lit || in->motion) {
		/* Off, or held on for as long as the movement lasts. */
		return;
	}
	if (falling || entered) {
		policy->off_at_ms = now_ms + policy->on_time_ms;
	}
	if (now_ms >= policy->off_at_ms) {
		policy->lit = false;
	}
}

void light_policy_update(struct light_policy *policy, const struct light_inputs *in, int64_t now_ms,
			 struct light_outputs *out)
{
	bool entered;
	uint8_t percent;

	*out = (struct light_outputs){0};

	if (!policy->started) {
		/* No edges on the first call: nothing was pressed or seen before it. */
		policy->started = true;
		policy->mode = LIGHT_MODE_OFF;
		policy->motion = true;
		policy->brightness = in->brightness;
		policy->colour_button = in->colour;
	}
	entered = in->mode != policy->mode;

	switch (in->mode) {
	case LIGHT_MODE_ON:
		policy->lit = true;
		break;
	case LIGHT_MODE_MOTION:
		motion_mode(policy, in, now_ms, entered);
		break;
	case LIGHT_MODE_OFF:
	default:
		policy->lit = false;
		break;
	}

	if (policy->lit && in->brightness && !policy->brightness) {
		policy->level = (policy->level + 1) % LIGHT_POLICY_LEVELS;
		out->save = true;
	}
	if (policy->lit && in->colour && !policy->colour_button) {
		policy->colour = (policy->colour + 1) % LIGHT_COLOUR_COUNT;
		out->save = true;
	}

	policy->mode = in->mode;
	policy->motion = in->motion;
	policy->brightness = in->brightness;
	policy->colour_button = in->colour;

	percent = policy->lit ? level_percent[policy->level] : 0;
	out->warm_percent = policy->colour != LIGHT_COLOUR_WHITE ? percent : 0;
	out->white_percent = policy->colour != LIGHT_COLOUR_WARM ? percent : 0;
	out->timer = policy->lit && in->mode == LIGHT_MODE_MOTION && !in->motion;
	out->timer_at_ms = policy->off_at_ms;
}
