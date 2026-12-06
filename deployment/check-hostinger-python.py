"""Check the isolated, non-root Python environment prepared by the real Hostinger command."""
import io
import os
import sys
from pathlib import Path

import grpc
import jq
import numpy
import pandas
import pymongo
from cryptography.hazmat.primitives import hashes
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas


assert os.getuid() == os.getgid() == 10001
assert sys.version_info[:2] == (3, 11)
assert os.confstr("CS_GNU_LIBC_VERSION").startswith("glibc ")
target = Path("/tmp/rteq-python-libs")
for package in (grpc, jq, numpy, pandas, pymongo):
    assert Path(package.__file__).resolve().is_relative_to(target), package.__name__
assert jq.compile(".x").input_value({"x": 3}).first() == 3
assert pandas.Series(numpy.array([1, 2])).sum() == 3
assert len(hashes.Hash(hashes.SHA256()).finalize()) == 32
assert (target / ".requirements-applied").read_bytes() == Path("/src/backend/requirements.txt").read_bytes()

font = TTFont("Invoice", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
assert all(ord(c) in font.face.charWidths for c in "Τιμολόγιο")
pdfmetrics.registerFont(font)
buffer = io.BytesIO()
pdf = canvas.Canvas(buffer)
pdf.setFont("Invoice", 12)
pdf.drawString(40, 80, "Τιμολόγιο")
pdf.save()
assert buffer.getvalue().startswith(b"%PDF-")
print("Hostinger Python 3.11, native libraries and Greek PDF font passed")
