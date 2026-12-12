"""Extract published values and independently check each PDF row."""

import re
from itertools import groupby

import pandas as pd
import pdfplumber
import pypdfium2


TRIPLET = re.compile(r"(-?\d+\.\d+)\s*\(\s*(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)\s*\)")
KINDS = ("physical", "emotional", "sexual")
VALUE_COLUMNS = [f"{k}_{s}_pct" for k in KINDS for s in ("estimate", "lower", "upper")]


def validate_iips(frame, expected):
    if len(frame) != expected or frame[["state_raw", "district_raw"]].isna().any().any():
        raise ValueError("IIPS table has missing labels or an unexpected record count")
    if frame.duplicated(["state_raw", "district_raw"]).any():
        raise ValueError("Duplicate IIPS state/district labels")
    for kind in KINDS:
        est, low, high = (frame[f"{kind}_{x}_pct"] for x in ("estimate", "lower", "upper"))
        if not (est.between(0, 100) & low.le(est) & est.le(high)).all():
            raise ValueError(f"Invalid published interval for {kind}")


def clean_iips(path, expected):
    records = []
    with pdfplumber.open(path) as document, pypdfium2.PdfDocument(path) as independent:
        for page in document.pages[1:]:
            other_page = independent[page.page_number - 1]
            other_text = other_page.get_textpage()
            for _, group in groupby(page.extract_words(), key=lambda word: round(word["top"], 1)):
                words = list(group)
                values = TRIPLET.findall(" ".join(w["text"] for w in words if w["x0"] >= 305))
                if len(values) != 3:
                    continue
                top = min(w["top"] for w in words)
                bottom = max(w["bottom"] for w in words)
                def independent_column(left, right):
                    return other_text.get_text_bounded(left, page.height - bottom - 1,
                                                       right, page.height - top + 1)
                # PDFium takes left, bottom, right, top bounds.
                state = " ".join(w["text"] for w in words if w["x0"] < 197)
                district = " ".join(w["text"] for w in words if 197 <= w["x0"] < 305)
                same_numbers = values == TRIPLET.findall(independent_column(305, page.width))
                compact = lambda s: re.sub(r"\s+", "", s)
                same_labels = compact(state + district) == compact(independent_column(0, 305))
                records.append([state or None, district or None, *[float(x) for t in values for x in t],
                                page.page_number, round(top, 2), same_numbers, same_labels])
            other_text.close()
            other_page.close()
    frame = pd.DataFrame(records, columns=["state_raw", "district_raw", *VALUE_COLUMNS,
                                           "pdf_page", "pdf_top", "numeric_verified", "labels_verified"])
    validate_iips(frame, expected)
    for kind in KINDS:
        frame[f"{kind}_interval_outside_pct_range"] = (
            frame[f"{kind}_lower_pct"].lt(0) | frame[f"{kind}_upper_pct"].gt(100))
    frame.insert(0, "iips_row_id", range(1, len(frame) + 1))
    return frame


def compare_appendix(iips, path):
    """Compare the model columns of journal appendix Table A2 with IIPS."""
    records = []
    with pdfplumber.open(path) as document:
        for page in document.pages[18:29]:
            for _, group in groupby(page.extract_words(), key=lambda word: round(word["top"], 1)):
                words = list(group)
                triplets = [TRIPLET.findall(" ".join(
                    w["text"] for w in words if left <= w["x0"] < right))
                    for left, right in ((295, 350), (415, 470), (535, 600))]
                if not all(len(values) == 1 for values in triplets):
                    continue
                label = " ".join(w["text"] for w in words if w["x0"] < 235)
                records.append([label, page.page_number, *[float(v) for t in triplets for v in t[0]]])
    columns = ["appendix_label", "appendix_pdf_page", *VALUE_COLUMNS]
    appendix = pd.DataFrame(records, columns=columns)
    if len(appendix) != len(iips):
        raise ValueError(f"Appendix A2 extraction returned {len(appendix)} records")
    result = iips[["iips_row_id", "state_raw", "district_raw", "pdf_page"]].copy()
    result["appendix_pdf_page"] = appendix.appendix_pdf_page
    result["appendix_label"] = appendix.appendix_label
    result["labels_agree"] = (
        (iips.state_raw + iips.district_raw).str.replace(r"\s+", "", regex=True)
        == appendix.appendix_label.str.replace(r"\s+", "", regex=True)
    )
    result["model_values_agree"] = iips[VALUE_COLUMNS].eq(appendix[VALUE_COLUMNS]).all(axis=1)
    return result
