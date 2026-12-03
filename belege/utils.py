import re
from functools import partial
from typing import Iterable

import lxml.etree as ET
from acdh_tei_pyutils.utils import extract_fulltext
from django.db import models
from django.db.models.query import QuerySet
from django_jsonform.models.fields import ArrayField

from belege.diacrit_lookup import DIACRIT_LOOKUP

MILESTONE_PATTERN = r'<g\s+ref=["\']([^"\']+)["\']\s*/?>'


def get_milestone_data(ref: str, dicrat_lookup: dict) -> tuple[str, str] | None:
    symbol = dicrat_lookup.get(ref)
    marker_match = re.search(r"(?:lettergroup|letter)-([^-]+)", ref)
    if symbol is None or marker_match is None:
        return None

    return marker_match.group(1).strip("|[]"), symbol


def replace_milestone(match: re.Match[str], dicrat_lookup: dict) -> str:
    milestone_data = get_milestone_data(match.group(1), dicrat_lookup)
    if milestone_data is None:
        return match.group(0)
    return milestone_data[0]


def normalize_diacritics(text: str, dicrat_lookup: dict = DIACRIT_LOOKUP) -> dict:
    return_value = {
        "normalized_letter": "",
        "symbol": "",
        "normalized_text": text,
    }

    for match in re.finditer(MILESTONE_PATTERN, text):
        milestone_data = get_milestone_data(match.group(1), dicrat_lookup)
        if milestone_data is not None:
            return_value["normalized_letter"], return_value["symbol"] = milestone_data
            break

    return_value["normalized_text"] = re.sub(
        MILESTONE_PATTERN,
        partial(replace_milestone, dicrat_lookup=dicrat_lookup),
        text,
    )
    return return_value


def annotate_text(
    orig_text: str, to_annotate: list[str], tag: str = "em", strip_this: bool = True
) -> str:
    if strip_this:
        orig_text = orig_text.replace("this:", "")

    if not to_annotate:
        return orig_text.strip()

    matches: list[tuple[int, int, str]] = []
    for needle in to_annotate:
        if not needle:
            continue

        idx = orig_text.find(needle)
        while idx != -1 and any(
            idx < end and idx + len(needle) > start for start, end, _ in matches
        ):
            idx = orig_text.find(needle, idx + 1)

        if idx != -1:
            matches.append((idx, idx + len(needle), needle))

    if not matches:
        return orig_text.strip()

    matches.sort(key=lambda item: item[0])

    parts: list[str] = []
    cursor = 0
    for start, end, needle in matches:
        parts.append(orig_text[cursor:start])
        parts.append(f"<{tag}>{needle}</{tag}>")
        cursor = end
    parts.append(orig_text[cursor:])
    return "".join(parts).strip()


def serialize_mixed_content(
    node: ET.Element, milestone_tags: tuple = ("g", "certainty")
) -> str:
    """
    Serialize the mixed content of `node` to a plain string, preserving
    milestone elements (e.g. tei:g) as inline tokens that carry their
    attributes, so information like @ref is not silently dropped.

    Regular child elements (non-milestone) are recursed into and their
    text content is inlined as well.
    """
    parts: list[str] = []
    if node.text:
        parts.append(node.text)
    for child in node:
        tag = ET.QName(child).localname
        if tag in milestone_tags:
            attrs = " ".join(
                f'{k.split("}}")[-1]}="{v}"' for k, v in child.attrib.items()
            )
            token = f"<{tag} {attrs}/>".strip()
            parts.append(f"{token}")
        else:
            parts.append(serialize_mixed_content(child, milestone_tags))
        if child.tail:
            parts.append(child.tail)
    text = "".join(parts)
    # collapse whitespace introduced by inline tokens/newlines
    text = " ".join(text.split())
    return text


def populate_fields_from_xml(doc, current_class):
    """Populate `current_class`'s fields from `doc` based on each field's `extra` metadata."""
    for field in current_class._meta.fields:
        if (
            hasattr(field, "extra")
            and "xpath" in field.extra
            and isinstance(field, (models.CharField, models.TextField))
            and not getattr(current_class, field.name)
        ):
            xpath_expr = field.extra["xpath"]
            node_type = field.extra.get("node_type", "text")
            try:
                nodes = doc.any_xpath(xpath_expr)[0]
            except IndexError:
                continue
            try:
                if node_type == "text":
                    value = serialize_mixed_content(nodes)
                else:
                    value = extract_fulltext(nodes)
            except AttributeError:
                value = nodes
            if isinstance(field, models.CharField):
                if field.max_length and len(value) > field.max_length:
                    value = value[: field.max_length]
                    if hasattr(current_class, "import_issue"):
                        current_class.import_issue = True
            if isinstance(field, (models.CharField, models.TextField)):
                value = value.strip()
            setattr(current_class, field.name, value)
        if isinstance(field, ArrayField) and not getattr(current_class, field.name):
            xpath_expr = field.extra["xpath"]
            node_type = field.extra.get("node_type", "text")
            try:
                nodes = doc.any_xpath(xpath_expr)
            except IndexError:
                continue
            values = []
            for node in nodes:
                try:
                    if node_type == "text":
                        value = serialize_mixed_content(node)
                    else:
                        value = extract_fulltext(node)
                except AttributeError:
                    value = node
                if isinstance(value, str):
                    value = value.strip()
                values.append(value)
            setattr(current_class, field.name, values)
        if (
            hasattr(field, "extra")
            and "xml_element" in field.extra
            and not getattr(current_class, field.name)
        ):
            xpath_expr = field.extra["xml_element"]
            items = []
            for node in doc.any_xpath(xpath_expr):
                items.append(node_to_json(node, limit_to=field.extra.get("limit_to")))
            if items:
                setattr(current_class, field.name, items)


def node_to_json(node: ET.Element, limit_to: str | None = None) -> dict:
    """Convert a node and its selected children to a JSON-compatible dict.

    Args:
        node: The XML element to convert.
        limit_to: An XPath expression evaluated relative to ``node``. When
            set, matching nodes provide the text and child fields. When
            omitted, the full node provides the text and direct children are
            included.

    Returns:
        A dictionary containing the node's text and attributes, plus the
        selected children grouped by tag and attributes.
    """
    children = (
        node.xpath(limit_to, namespaces={"tei": "http://www.tei-c.org/ns/1.0"})
        if limit_to is not None
        else node
    )
    text = (
        " ".join(serialize_mixed_content(child) for child in children)
        if limit_to is not None
        else serialize_mixed_content(node)
    )
    item = {"text": text}
    for attr_name, attr_value in node.attrib.items():
        item[attr_name.split("}")[-1]] = attr_value
    for child in children:
        tag_name = child.tag.split("}")[-1]
        if child.attrib:
            attributes = "__".join(
                f"{attr_name.split('}')[-1]}_{attr_value}"
                for attr_name, attr_value in sorted(child.attrib.items())
            )
            tag_name = f"{tag_name}__{attributes}"
        item.setdefault(tag_name, []).append(serialize_mixed_content(child))
    return item


def transform_record(raw: dict) -> dict:
    out = {}
    for key, v in raw.items():
        # Normalize QuerySets explicitly
        if isinstance(v, QuerySet):
            v = list(v)
        # Some Django related managers may appear (e.g. ManyRelatedManager);
        # catch generic iterables except strings/bytes
        elif (
            not isinstance(v, (str, bytes, list, dict))
            and hasattr(v, "__iter__")
            and not isinstance(v, Iterable)  # narrow - safety; Iterable imported
        ):
            # Fallback path (likely not hit often)
            try:
                v = list(v)  # type: ignore[arg-type]
            except Exception:
                pass

        if key == "id":
            # Keep primary key as-is (string)
            out[key] = str(v)
        elif v in ("", None, []):
            out[key] = []
        elif hasattr(v, "exists") and callable(getattr(v, "exists")) and not v.exists():
            out[key] = []
        elif isinstance(v, list):
            # Coerce every element to string for Typesense
            out[key] = [str(x) for x in v if x not in (None, "")]
        else:
            out[key] = [str(v)]
    return out
