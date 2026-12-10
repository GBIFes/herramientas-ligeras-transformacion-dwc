import requests

API = "https://api.gbif.org/v1"
IPT_KEY = "2a3f6a56-7591-4f05-8c4c-a1bb77aa4ea6"

orgs = {}
offset = 0
limit = 100

while True:
    r = requests.get(
        f"{API}/dataset/search?installationKey={IPT_KEY}&limit={limit}&offset={offset}",
        timeout=30,
    )
    r.raise_for_status()
    data = r.json()
    for ds in data.get("results", []):
        k = (ds.get("publishingOrganizationKey") or "").strip()
        t = (ds.get("publishingOrganizationTitle") or "").strip()
        if k and t:
            orgs[k] = t
    if data.get("endOfRecords", True) or not data.get("results"):
        break
    offset += limit

# Completar títulos desde /v1/organization/{key} si hiciera falta
for k, t in list(orgs.items()):
    if not t:
        try:
            od = requests.get(f"{API}/organization/{k}", timeout=20).json()
            orgs[k] = (od.get("title") or "").strip()
        except Exception:
            pass

print(f"Total organizaciones distintas en el IPT: {len(orgs)}\n")
for k, t in sorted(orgs.items(), key=lambda x: x[1].lower()):
    marca = " <-- POSIBLE CSIC/IEO/INIA" if any(
        w in t.upper() for w in ("CSIC", "IEO", "INIA", "OCB", "DOÑANA", "BOTÁNICO", "MEDITERRÁNEO")
    ) else ""
    print(f"- {t} ({k}){marca}")