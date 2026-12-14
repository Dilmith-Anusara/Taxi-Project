"""Compare ways of giving the pickup zone to the quantile forest (stage 6).

C: the zone's usual trip time. D: the zone's position and distance to JFK.
The rules for the comparison are in project-brief.md (2026-12-11 to 2026-12-13).

So far: section 1, the zone positions needed for D.
"""
import duckdb
import pandas as pd
import shapefile
from shapely.geometry import shape

JFK_ZONE = 132
FEET_PER_MILE = 5280


# ---- section 1: the position of every zone (for D) ----

# 1a. centre point of each zone outline on the TLC map (the map is measured in feet)
reader = shapefile.Reader("data/raw/taxi_zones/taxi_zones/taxi_zones.shp")

centre_rows = []
for item in reader.shapeRecords():
    outline = shape(item.shape.__geo_interface__)
    centre = outline.centroid
    centre_rows.append({'zone': item.record['LocationID'],
                        'x_feet': centre.x,
                        'y_feet': centre.y})
centres = pd.DataFrame(centre_rows)

# 1b. measure from the centre of JFK, in miles
#     miles_east:  positive = east of JFK,  negative = west
#     miles_north: positive = north of JFK, negative = south
jfk = centres[centres['zone'] == JFK_ZONE].iloc[0]
centres['miles_east'] = (centres['x_feet'] - jfk['x_feet']) / FEET_PER_MILE
centres['miles_north'] = (centres['y_feet'] - jfk['y_feet']) / FEET_PER_MILE

# 1c. add the name and the distance to JFK that src/clean.py already worked out
zones = duckdb.sql("""
  SELECT LocationID AS zone,
         Zone AS zone_name,
         Borough AS borough,
         min_miles_to_jfk AS miles_to_jfk
  FROM read_parquet('data/processed/zones.parquet')
""").df()

zone_position = centres[['zone', 'miles_east', 'miles_north']].merge(zones, on='zone', how='left')

# 1d. checks: stop if something is wrong
if len(zone_position) != len(centres):
    raise SystemExit("the join changed the number of zones")
if zone_position['zone'].duplicated().any():
    raise SystemExit("a zone appears twice")
if zone_position[['miles_east', 'miles_north', 'miles_to_jfk']].isna().any().any():
    raise SystemExit("a zone has no position or no distance")

print("zones with a position:", len(zone_position))

examples = zone_position[zone_position['zone'].isin([132, 138, 1, 161])]
columns = ['zone', 'zone_name', 'miles_east', 'miles_north', 'miles_to_jfk']
print(examples[columns].sort_values('zone').round(1).to_string(index=False))
