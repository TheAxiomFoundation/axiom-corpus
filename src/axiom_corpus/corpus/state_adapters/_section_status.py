"""Whole-section labels shared by state statute readers."""

import re


def section_label(heading: str | None, body: str | None, *statuses: str) -> str | None:
    """Only headings can have a caption before a bracketed status."""
    for text, is_heading in ((heading, True), (body, False)):
        label = (text or "").strip().rstrip(".").strip()
        if is_heading:
            suffix = re.search(r"(?:^|\s)(\[\w+\.?\]|\(\w+\.?\))$", label)
            if suffix:
                label = suffix[1]
        if re.fullmatch(r"\[\w+\.?\]|\(\w+\.?\)", label):
            label = label[1:-1].rstrip(".")
        if label.lower() in statuses:
            return label.lower()
    return None
