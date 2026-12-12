"""Translate BOM-marked Unicode text for review while keeping stored blobs byte-exact."""
import codecs
from pathlib import Path
import sys

ENCODINGS = {codecs.BOM_UTF32_LE: "utf-32-le", codecs.BOM_UTF32_BE: "utf-32-be",
             codecs.BOM_UTF16_LE: "utf-16-le", codecs.BOM_UTF16_BE: "utf-16-be",
             codecs.BOM_UTF8: "utf-8"}


def unpack(data):
    for bom, encoding in ENCODINGS.items():
        if data.startswith(bom):
            content = data[len(bom):].decode(encoding)
            if "\0" in content:
                break
            return content.encode("utf-8"), bom
    else:
        if b"\0" not in data:
            return data, b""
    raise ValueError("NUL bytes in input. Choose text without NULs or check the byte order mark.")


def pack(text, bom):
    if not bom:
        return text
    return bom + text.decode("utf-8").encode(ENCODINGS[bom])


if __name__ == "__main__":
    # Git's local diff driver calls this copy inside the private audit repo.
    sys.stdout.buffer.write(unpack(Path(sys.argv[1]).read_bytes())[0])
