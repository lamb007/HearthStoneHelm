"""Fixed search budgets for Wild cross duels. Keep analysis independent of PyTorch."""

# The original two-game protocol relied on the default zero EV prior.
BEAM_EV = dict(search_mode="beam_ev", lethal_ms=0, plan_reuse=1, beam_w=8, beam_boost_w=12,
               beam_branch=4, beam_top_k=8, ev_worlds=12, mull_draws=16)

PROFILES = {
    "beam_ev": dict(BEAM_EV, ev_prior_lambda=0.0),
    "advisor": dict(search_mode="gumbel", rollout_k=16, gumbel_m=8, lethal_k=64, q_agg="world2max",
                    eot_eval="delta", q_norm="minmax", delta_v_beta=0.0, lethal_ms=15, plan_reuse=1,
                    mull_draws=16, ev_rerank_top=4, ev_prior_lambda=0.002, ev_worlds=12),
}


def profile_fields(profile, swap_slots=False):
    search = PROFILES[profile]
    return dict(profile=profile, search=search, baseline_search=search,
                candidate_slot=int(swap_slots), baseline_slot=int(not swap_slots))


def validate_profile(report, profile, swap_slots=False):
    if not isinstance(profile, str) or profile not in PROFILES:
        raise ValueError(f"Unknown duel profile: {profile}")
    for key, expected in profile_fields(profile, swap_slots).items():
        actual = report.get(key)
        # JSON booleans must not count as numeric budgets or slot IDs.
        if actual != expected or type(actual) is not type(expected) or (
                isinstance(expected, dict) and any(type(v) is bool for v in actual.values())):
            raise ValueError(f"Invalid {key} for {profile} duel")


_GAME_FIELDS = {
    "Profile": "profile",
    "CandidateSearch": "search",
    "BaselineSearch": "baseline_search",
    "CandidateSlot": "candidate_slot",
    "BaselineSlot": "baseline_slot",
}


def game_profile(row):
    return {key: row[name] for name, key in _GAME_FIELDS.items() if name in row}
