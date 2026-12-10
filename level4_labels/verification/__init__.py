"""Re-verification of the nationwide label database (level4_labels/nationwide outputs).

Reads only: the published CSV outputs (the data under test), the PDF text caches (pdftotext -table, keyed by PDF
sha256) and the source PDFs themselves (for hashing). It does not import the collection merge code
(level4_labels.nationwide.merge / list_parser): every cross-check is derived from a second official table or from the
source line itself. Writes only under data/audit/labels_nationwide/independent_verification/ (plus the two audit CSVs the
brief names).
"""
