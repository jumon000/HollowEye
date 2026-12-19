"""Single source of truth for vocabularies (VLM prompt, validator and NL compiler import these).

The property: a gated residential apartment complex that the drone patrols every day.

    boundary_north (wall) ─────────────────────────────────────────────
      garden (lawns, kids' play area)    terrace (rooftop, drone dock)    utility (transformer, water tanks)
      lobby (tower entrance)             basement (residents' car park ramp)
      parking (visitor parking)          driveway (internal road)
      main_gate (security gate + guard cabin)
    boundary_south (wall) ─────────────────────────────────────────────
"""
ZONES = ["main_gate", "driveway", "parking", "lobby", "basement", "garden", "terrace", "utility",
         "boundary_north", "boundary_south"]
OBJECT_TYPES = ["person", "vehicle", "animal", "package", "drone", "other"]
ACTIONS = ["entering", "exiting", "standing", "moving", "parked", "loitering_candidate",
           "carrying", "climbing", "running", "lying", "fighting", "dragging"]
# residents have no business on the boundary walls, in the utility area, or on the drone's rooftop terrace
RESTRICTED_ZONES = ["utility", "boundary_north", "boundary_south", "terrace"]

# zone centroids (lat, lon) for the telemetry simulator (a ~120 m x 150 m complex)
ZONE_CENTROIDS = {
    "main_gate": (12.97160, 77.59460), "driveway": (12.97175, 77.59485), "parking": (12.97150, 77.59520),
    "lobby": (12.97195, 77.59495), "basement": (12.97185, 77.59515), "garden": (12.97215, 77.59540),
    "terrace": (12.97200, 77.59500), "utility": (12.97225, 77.59465), "boundary_north": (12.97245, 77.59495),
    "boundary_south": (12.97110, 77.59490),
}
# which zones are physically adjacent (used when re-identifying people with no attributes)
ADJACENT = {
    "main_gate": {"driveway", "boundary_south", "parking"}, "driveway": {"main_gate", "basement", "parking", "lobby"},
    "parking": {"driveway", "main_gate", "boundary_south"}, "lobby": {"driveway", "garden", "basement", "terrace"},
    "basement": {"driveway", "lobby"}, "garden": {"lobby", "boundary_north", "utility"},
    "terrace": {"lobby"}, "utility": {"garden", "boundary_north"},
    "boundary_north": {"garden", "utility"}, "boundary_south": {"main_gate", "parking"},
}


def zone_h(zone: str) -> str:
    return zone.replace("_", " ")
