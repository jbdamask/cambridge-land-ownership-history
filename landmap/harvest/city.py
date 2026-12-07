"""Harvest today's City of Cambridge data once: parcels, property database, boundary, streets, address points.

Run: .venv/bin/python -m landmap.harvest.city

Each file goes through landmap.store, so a second run finds every saved copy in data/manifest/city.jsonl
and makes no request. The City GIS publishes its layers as GeoJSON in its public GitHub repository
cambridgegis/cambridgegis_data; the property database also comes from the city's open data portal.
Each dataset's README or data dictionary is saved beside it, since it declares the coordinate system
and the fields.
"""
from __future__ import annotations

import csv
import io
import json
import sys

from landmap.store import Store

GROUP = "city"
GIS = "https://raw.githubusercontent.com/cambridgegis/cambridgegis_data/main"
PORTAL = "https://data.cambridgema.gov"
CITY = "https://www.cambridgema.gov"

# (dataset id, title, url[, file name to save as]). Checked on 2026-12-07: the GIS repository has parcels and a property
# database for FY2013 to FY2027; the portal's "Cambridge Property Database FY2026" is waa7-ibdu.
FILES = [
    ("city-parcels-fy2027", "Assessing Parcels FY2027 (GeoJSON)",
     f"{GIS}/Assessing/FY2027/FY2027_Parcels/ASSESSING_ParcelsFY2027.geojson"),
    ("city-parcels-fy2027", "Assessing Parcels FY2027 data dictionary",
     f"{GIS}/Assessing/FY2027/FY2027_Parcels/ASSESSING_ParcelsFY2027.md"),
    ("city-parcels-fy2026", "Assessing Parcels FY2026 (GeoJSON)",
     f"{GIS}/Assessing/FY2026/FY2026_Parcels/ASSESSING_ParcelsFY2026.geojson"),
    ("city-parcels-fy2026", "Assessing Parcels FY2026 data dictionary",
     f"{GIS}/Assessing/FY2026/FY2026_Parcels/ASSESSING_ParcelsFY2026.md"),
    ("city-property-fy2026", "Cambridge Property Database FY2026 (CSV export, waa7-ibdu)",
     f"{PORTAL}/api/views/waa7-ibdu/rows.csv?accessType=DOWNLOAD"),
    ("city-property-fy2026", "Cambridge Property Database FY2026 (portal metadata, waa7-ibdu)",
     f"{PORTAL}/api/views/waa7-ibdu.json"),
    ("city-property-fy2027", "Assessing Property Database FY2027 (CSV, City GIS repository)",
     f"{GIS}/Assessing/FY2027/FY2027_Parcels/ASSESSING_PropertyDatabase_FY2027.csv"),
    ("city-property-fy2027", "Cambridge Property Database FY2027 (portal metadata, 4xjz-zvc9)",
     f"{PORTAL}/api/views/4xjz-zvc9.json"),
    ("city-property-fy2027", "Cambridge Property Database FY2016-FY2027 (portal metadata, eey2-rv59)",
     f"{PORTAL}/api/views/eey2-rv59.json"),
    # Neither portal page states FY2027's assessment date; these city pages were saved looking for it,
    # and the newsletter states it (data/city/today.json).
    ("city-property-fy2027", "Cambridge Property Database search page (City of Cambridge Assessing)",
     f"{CITY}/propertydatabase", "propertydatabase.html"),
    ("city-property-fy2027", "Assessing Department page (City of Cambridge), the portal metadata attribution link",
     f"{CITY}/assess", "assess.html"),
    ("city-property-fy2027", "FY27 Understanding Your Taxes Newsletter (City of Cambridge Finance)",
     f"{CITY}/Departments/Finance/publications/2026/fy27understandingyourtaxesnewsletter",
     "fy27understandingyourtaxesnewsletter.pdf"),
    ("city-portal-catalog", "Open data portal search: property database",
     f"{PORTAL}/api/catalog/v1?domains=data.cambridgema.gov&q=property%20database&limit=50"),
    ("city-boundary", "City Boundary (GeoJSON)",
     f"{GIS}/Boundary/City_Boundary/BOUNDARY_CityBoundary.geojson"),
    ("city-boundary", "City Boundary README",
     f"{GIS}/Boundary/City_Boundary/README.md"),
    ("city-streets", "Street Centerlines (GeoJSON)",
     f"{GIS}/Trans/Street_Centerlines/TRANS_Centerlines.geojson"),
    ("city-streets", "Street Centerlines README",
     f"{GIS}/Trans/Street_Centerlines/README.md"),
    ("city-address-points", "Address Points (GeoJSON)",
     f"{GIS}/Address/Address_Points/ADDRESS_AddressPoints.geojson"),
    ("city-address-points", "Address Points README",
     f"{GIS}/Address/Address_Points/README.md"),
    # The 2014 and 2020 eras (docs/DATA.md "Past city eras"), and today's neighborhoods for the gap log.
    # Checked on 2026-12-07: the GIS repository lists Assessing/FY2015/FY2015_Parcels and
    # Assessing/FY2021/FY2021_Parcels, and Boundary/CDD_Neighborhoods.
    ("city-property-fy2015", "Cambridge Property Database FY2015 (CSV export, crnm-mw9n)",
     f"{PORTAL}/api/views/crnm-mw9n/rows.csv?accessType=DOWNLOAD"),
    ("city-property-fy2015", "Cambridge Property Database FY2015 (portal metadata, crnm-mw9n)",
     f"{PORTAL}/api/views/crnm-mw9n.json"),
    ("city-parcels-fy2015", "Assessing Parcels FY2015 (GeoJSON)",
     f"{GIS}/Assessing/FY2015/FY2015_Parcels/ASSESSING_ParcelsFY2015.geojson"),
    ("city-parcels-fy2015", "Assessing Parcels FY2015 data dictionary",
     f"{GIS}/Assessing/FY2015/FY2015_Parcels/ASSESSING_ParcelsFY2015.md"),
    # The portal's FY2015 CSV has rows for 12,332 of the FY2015 parcels' lots; the GIS repository's copy
    # of the same year is saved with its README to find owners for the rest (bead
    # cambridge-land-ownership-history-m5u; listed in Assessing/FY2015/FY2015_Parcels on 2026-12-07).
    ("city-property-fy2015", "Assessing Property Database FY2015 (CSV, City GIS repository)",
     f"{GIS}/Assessing/FY2015/FY2015_Parcels/ASSESSING_PropertyDatabase_FY2015.csv"),
    ("city-property-fy2015", "Assessing Parcels FY2015 README (City GIS repository)",
     f"{GIS}/Assessing/FY2015/FY2015_Parcels/README.md"),
    # The GIS copy's Owners text runs owner and mailing address together; the 2014 era reads an owner from
    # it only where a city row for the same map-lot spells the name, this dataset's among them (docs/DATA.md
    # "Owners read from owner text"; saved 2026-12-07 for bead cambridge-land-ownership-history-i0u).
    ("city-property-fy2016-fy2027", "Cambridge Property Database FY2016-FY2027 (CSV export, eey2-rv59)",
     f"{PORTAL}/api/views/eey2-rv59/rows.csv?accessType=DOWNLOAD"),
    ("city-property-fy2021", "Cambridge Property Database FY2021 (CSV export, k3sc-zkk7)",
     f"{PORTAL}/api/views/k3sc-zkk7/rows.csv?accessType=DOWNLOAD"),
    ("city-property-fy2021", "Cambridge Property Database FY2021 (portal metadata, k3sc-zkk7)",
     f"{PORTAL}/api/views/k3sc-zkk7.json"),
    # The portal's FY2021 CSV has no address column; the GIS repository's copy of the same year is
    # saved for its Address (docs/DATA.md "Past city eras", bead cambridge-land-ownership-history-i9u).
    ("city-property-fy2021", "Assessing Property Database FY2021 (CSV, City GIS repository)",
     f"{GIS}/Assessing/FY2021/FY2021_Parcels/ASSESSING_PropertyDatabase_FY2021.csv"),
    ("city-parcels-fy2021", "Assessing Parcels FY2021 (GeoJSON)",
     f"{GIS}/Assessing/FY2021/FY2021_Parcels/ASSESSING_ParcelsFY2021.geojson"),
    ("city-parcels-fy2021", "Assessing Parcels FY2021 data dictionary",
     f"{GIS}/Assessing/FY2021/FY2021_Parcels/ASSESSING_ParcelsFY2021.md"),
    ("city-neighborhoods", "CDD Neighborhoods (GeoJSON)",
     f"{GIS}/Boundary/CDD_Neighborhoods/BOUNDARY_CDDNeighborhoods.geojson"),
    ("city-neighborhoods", "CDD Neighborhoods README",
     f"{GIS}/Boundary/CDD_Neighborhoods/README.md"),
]


def count_rows(path) -> str:
    """A short description of what a saved copy holds: features, CSV rows, or bytes."""
    name = path.name.lower()
    if name.endswith(".geojson"):
        d = json.loads(path.read_bytes())
        crs = (d.get("crs") or {}).get("properties", {}).get("name", "no crs member (WGS84)")
        return f"{len(d.get('features', []))} features, {crs}"
    if name.endswith(".csv"):
        with open(path, encoding="utf-8-sig", newline="") as f:
            return f"{sum(1 for _ in csv.DictReader(f))} rows"
    return f"{path.stat().st_size} bytes"


def harvest(store: Store | None = None, out=sys.stdout) -> int:
    """Fetch every file not yet saved. Returns the number of requests made."""
    store = store or Store()
    for dataset, title, url, *name in FILES:
        res = store.fetch(url, GROUP, dataset, title, filename=name[0] if name else None)
        how = "fetched" if res.requested else "saved copy"
        print(f"{dataset}: {how}: {res.row['store_path']} ({count_rows(res.path)})", file=out)
    print(f"{store.requests} requests made; {len(FILES)} files listed in data/manifest/{GROUP}.jsonl", file=out)
    return store.requests


if __name__ == "__main__":
    harvest()
