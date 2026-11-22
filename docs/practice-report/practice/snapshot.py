import hashlib
import json
from inventory.models import Event, Item, Place, Stocktake

def digest(query):
    checksum = hashlib.sha256()
    total = 0
    for row in query.iterator():
        parts = [hashlib.sha256(bytes(v)).hexdigest()
                 if isinstance(v, (bytes, bytearray, memoryview)) else v for v in row]
        line = json.dumps(parts, sort_keys=True, default=str, ensure_ascii=True)
        checksum.update((line + "\n").encode("ascii"))
        total += 1
    return total, checksum.hexdigest()

queries = {
    "events": Event.objects.order_by("pk").values_list("pk","item_id","actor_id","action","created_at","before","after"),
    "items": Item.objects.order_by("pk").values_list("pk","name","place_id","holder_id","version","photo"),
    "places": Place.objects.order_by("pk").values_list("pk","name","kind_id","is_zone"),
    "reports_with_pdf": Stocktake.objects.exclude(pdf__isnull=True).order_by("pk").values_list("pk","snapshot","pdf"),
}
for title, query in queries.items():
    total, checksum = digest(query)
    print(title, total, checksum)
