"""Normalised lookup keys preserve the original Census names and codes."""

import re
import unicodedata


def normalize(value):
    text = unicodedata.normalize("NFKD", str(value)).casefold().replace("&", " and ")
    return re.sub(r"[^a-z0-9]", "", text)


def state_key(value, aliases):
    base = normalize(value)
    return aliases.get(base, base)


def district_master(census, rules):
    aliases = {normalize(k): normalize(v) for k, v in rules.get("state_aliases", {}).items()}
    master = census.copy()
    master["state_key"] = master.state_name.map(lambda value: state_key(value, aliases))
    master["district_key"] = master.district_name.map(normalize)
    return master
