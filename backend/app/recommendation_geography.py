"""Keep an agent-selected destination separate from a proximity anchor."""
from .transport_geography import city_name


def same_city(place,city):
 return not city or city_name(place.get('city',''))==city_name(city)


def city_places(places,city):
 # A known contradictory city is never rescued by a short distance or stale focus.
 return [p for p in places if same_city(p,city)]


def anchor_for_search(s,city,day,refs=(),nearby=False):
 if not nearby:return None
 archive=s['place_archive']
 valid=lambda p:not p.get('virtual') and same_city(p,city)
 explicit=[archive[pid] for pid in refs if pid in archive and valid(archive[pid])]
 if explicit:return explicit[0]
 rows=[archive[pid] for pid in s['stop_ids'] if pid in archive and s['stop_settings'].get(pid,{}).get('day',1)==day and valid(archive[pid])]
 return rows[-1] if rows else None
