"""Low-level reading of transparency-law files.

Handles everything the chains throw at us:
* .gz / .zip / plain .xml (detected by magic bytes, not by extension)
* UTF-8, UTF-8 with BOM, UTF-16 with BOM (Carrefour Stores), windows-1255 /
  ISO-8859-8 (older Bina/BigID files, often with a wrong encoding declaration)
* Tag names in any case (ChainId / ChainID / CHAINID) and namespaced tags
* Streaming with iterparse, so a 50MB PriceFull file does not need 50MB of tree
"""
import gzip
import io
import re
import zipfile
import xml.etree.ElementTree as ET

_DECL_RE = re.compile(rb"^\s*<\?xml[^>]*\?>", re.S)


def read_bytes(path_or_bytes):
    """Return the raw (decompressed) XML bytes of a file path or bytes object."""
    if isinstance(path_or_bytes, (bytes, bytearray)):
        data = bytes(path_or_bytes)
    else:
        with open(path_or_bytes, "rb") as fh:
            data = fh.read()
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    elif data[:4] == b"PK\x03\x04":
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = [n for n in zf.namelist() if not n.endswith("/")]
            data = zf.read(names[0])
    return data


def to_utf8(data):
    """Decode with a fallback chain and return clean UTF-8 bytes without an XML declaration."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16")
    elif data[:3] == b"\xef\xbb\xbf":
        text = data[3:].decode("utf-8", errors="replace")
    else:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            # windows-1255 is a superset of ISO-8859-8 (adds niqqud etc.)
            text = data.decode("cp1255", errors="replace")
    body = text.encode("utf-8")
    body = _DECL_RE.sub(b"", body, count=1)
    return body.lstrip()


def local(tag):
    """'{ns}ChainID' / 'ASX:values' -> 'chainid'."""
    if "}" in tag:
        tag = tag.rsplit("}", 1)[1]
    if ":" in tag:
        tag = tag.rsplit(":", 1)[1]
    return tag.lower()


def element_to_dict(el):
    """Flatten an element: leaf children -> {lowercase_tag: text}. Nested containers -> list of dicts."""
    out = {}
    for child in el:
        name = local(child.tag)
        if len(child):
            out.setdefault("_children", []).append((name, child))
        else:
            txt = (child.text or "").strip()
            # keep first non-empty value (some files repeat tags)
            if name not in out or (not out[name] and txt):
                out[name] = txt
    return out


def iter_records(xml_bytes, record_tags, accept=None):
    """Stream the document and yield (header_dict, record_element) for every record.

    `record_tags` is a set of lowercase tag names that mark a record
    (e.g. {"item", "product"} for price files). `accept(el)` can reject a
    candidate (e.g. an <Item> without <ItemCode>).
    The header is the dict of leaf values seen outside records so far
    (chainid, subchainid, storeid, chainname, subchainname, ...).
    SubChain wrappers in Stores files update the header per block.
    """
    header = {}
    record_depth = 0
    for event, el in ET.iterparse(io.BytesIO(xml_bytes), events=("start", "end")):
        name = local(el.tag)
        if event == "start":
            if name in record_tags or record_depth:
                record_depth += 1
            continue
        if record_depth:
            record_depth -= 1
            if record_depth == 0:
                if accept is None or accept(el):
                    yield header, el
                el.clear()
            continue
        if len(el) == 0:
            header[name] = (el.text or "").strip()
        elif name == "subchain":
            for k in ("subchainid", "subchainname"):
                header.pop(k, None)
