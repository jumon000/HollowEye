# Rules to try on the Rules page (plain English → compiled → validated → backtested → activated)

- Alert if any vehicle is in the garden at night
- Alert if a person stays in the basement for more than 10 minutes at night
- Alert if a person stays at the lobby for more than 10 minutes
- Alert if an animal is in the basement
- Alert if any vehicle is parked in the driveway at night

Fields a rule can use: dwell_seconds, visits_today, seconds_since_first_seen, is_night, zone_is_restricted, action,
attrs.color / attrs.make / attrs.model / attrs.subtype. Each rule has severity, cooldown, an active time window,
a message template and a recommendation (see default_rules.yaml).
