import re
from dataclasses import dataclass

from django.conf import settings

from identifiers import CATALOG_DIGITS

# The canonical origin uses lowercase DNS names, with no port or trailing slash.
DNS_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
HTTPS_ORIGIN = re.compile(rf"https://{DNS_LABEL}(?:\.{DNS_LABEL})+")
NUMBER_LENGTH = CATALOG_DIGITS
LEGACY_NUMBER = re.compile(r"[0-9]{8}")
PUBLIC_NUMBER = rf"(?:{LEGACY_NUMBER.pattern}|[0-9]{{{NUMBER_LENGTH}}})"
ITEM = "item"
PLACE = "place"
LABEL = re.compile(
    rf"(?P<origin>{HTTPS_ORIGIN.pattern})/q/"
    rf"(?P<kind>{ITEM}|{PLACE})/(?P<number>{PUBLIC_NUMBER})/"
)
MAX_ORIGIN_LENGTH = len("https://") + 253
MAX_LABEL_LENGTH = MAX_ORIGIN_LENGTH + len("/q/place//") + NUMBER_LENGTH


class InvalidLabel(ValueError):
    pass


@dataclass(frozen=True)
class Label:
    kind: str
    number: str


def label_value(kind, number, *, origin=None):
    return f"{origin or settings.QR_ORIGIN}/q/{kind}/{number}/"


def read_label(value):
    match = LABEL.fullmatch(value)
    if not match or len(match["origin"]) > MAX_ORIGIN_LENGTH:
        raise InvalidLabel("Этот QR-код не похож на метку QRTrail.")
    if match["origin"] != settings.QR_ORIGIN:
        raise InvalidLabel("Метка другой установки. Сканируйте метку этой установки.")
    return Label(match["kind"], match["number"])
