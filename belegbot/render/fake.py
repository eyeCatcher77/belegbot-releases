"""Test-Renderer: schreibt ein kleines, gültiges PDF und merkt sich das HTML."""

from __future__ import annotations

from pathlib import Path

from belegbot.render.base import RenderResult


def minimal_pdf(text: str = "BelegBot") -> bytes:
    safe = "".join(c for c in text if c.isascii() and c not in "()\\")[:60]
    content = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


class FakeRenderer:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.calls: list = []

    def render(self, html: str, out_path: Path) -> RenderResult:
        self.calls.append(html)
        if self.fail:
            return RenderResult(False, None, "absichtlicher Fehler")
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(minimal_pdf(f"Render {len(self.calls)}"))
        return RenderResult(True, out_path, "")
