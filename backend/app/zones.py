"""Single source of truth for vocabularies (VLM prompt, validator and NL compiler import these)."""
ZONES = ["main_gate", "driveway", "garage", "parking", "warehouse", "perimeter_north",
         "perimeter_south", "backyard", "dock"]
OBJECT_TYPES = ["person", "vehicle", "animal", "package", "drone", "other"]
ACTIONS = ["entering", "exiting", "standing", "moving", "parked", "loitering_candidate",
           "carrying", "climbing", "running"]
RESTRICTED_ZONES = ["warehouse", "perimeter_north", "perimeter_south"]

# zone centroids (lat, lon) for the telemetry simulator
ZONE_CENTROIDS = {
    "main_gate": (12.97160, 77.59460), "driveway": (12.97175, 77.59485), "garage": (12.97190, 77.59510),
    "parking": (12.97150, 77.59520), "warehouse": (12.97210, 77.59470), "perimeter_north": (12.97240, 77.59490),
    "perimeter_south": (12.97110, 77.59490), "backyard": (12.97200, 77.59540), "dock": (12.97180, 77.59450),
}
# which zones are physically adjacent (used when re-identifying people with no attributes)
ADJACENT = {
    "main_gate": {"driveway"}, "driveway": {"main_gate", "garage", "parking"}, "garage": {"driveway", "backyard"},
    "parking": {"driveway", "warehouse"}, "warehouse": {"parking", "perimeter_north", "dock"},
    "perimeter_north": {"warehouse", "backyard"}, "perimeter_south": {"main_gate", "parking"},
    "backyard": {"garage", "perimeter_north"}, "dock": {"warehouse"},
}


def zone_h(zone: str) -> str:
    return zone.replace("_", " ")
