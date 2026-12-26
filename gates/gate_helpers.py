"""Small pure helpers of the static gate (no engine), kept apart so the regress cases can import them."""

def physics_seen(centre_probe_hit, walkable_hits):
    """G7 'trace sanity': the physics scene is up when ANY trace of the volume hit something.  The one probe through the centre of a volume can miss for good reasons
    (FR-Morphine-Beta006: both water volumes lie over a deep pit with nothing below), while the footprint traces near the top do hit floor."""
    return bool(centre_probe_hit) or walkable_hits > 0
