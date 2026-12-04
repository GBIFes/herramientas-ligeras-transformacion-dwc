from wikidata_client import WikidataClient

client = WikidataClient()

result = client.search(
    "Real Jardín Botánico Madrid"
)

for item in result["search"][:10]:

    print(
        item["id"],
        item.get("label", ""),
        item.get("description", "")
    )
